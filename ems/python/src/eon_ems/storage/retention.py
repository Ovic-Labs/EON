"""Restriction takes effect on request. Destruction and completion commit together."""

import re
from typing import Any
from uuid import uuid4

from .database import DB, Database, plus
from .ports import Access, StorageError, require


def identifier(value: str) -> str:
    require(type(value) is str and re.fullmatch("[a-f0-9]{32}", value))
    return value


def bounded(n: int) -> int:
    require(type(n) is int and 1 <= n <= 100)
    return n


class Retention(Database):
    def _purge(self, c: DB, t: str, eid: str, reason: str) -> None:
        row = c.execute(
            "SELECT session,scope,source,policy FROM events JOIN source_refs ON event=id WHERE id=?",
            (eid,),
        ).fetchone()
        require(row, "INTEGRITY_ERROR")
        session, scope, source, policy = row
        purge = plus(t, min(policy, 86400))
        # Historical revisions can also identify the erased source.
        c.execute(
            """DELETE FROM insights WHERE id IN (
            SELECT item FROM insight_evidence WHERE memory IN
            (SELECT id FROM memories WHERE event=?))""",
            (eid,),
        )
        c.execute("INSERT INTO tombstones VALUES(?,?)", (source, purge))
        c.execute(
            "DELETE FROM episodes WHERE id IN (SELECT episode FROM episode_events WHERE event=?)",
            (eid,),
        )
        c.execute(
            "UPDATE deletions SET state='COMPLETED',completed=?,updated=?,purge=? WHERE event=?",
            (t, t, purge, eid),
        )
        require(
            c.execute("DELETE FROM events WHERE id=?", (eid,)).rowcount == 1,
            "INTEGRITY_ERROR",
        )
        c.execute(
            "DELETE FROM sessions WHERE id=? AND NOT EXISTS(SELECT 1 FROM events WHERE session=?)",
            (session, session),
        )
        require(
            not c.execute("SELECT 1 FROM events WHERE id=?", (eid,)).fetchone(),
            "INTEGRITY_ERROR",
        )
        self._log(c, t, scope, reason)

    def _sweep(self, c: DB, at: str) -> int:
        c.execute("DELETE FROM audit WHERE purge<=?", (at,))
        c.execute("DELETE FROM tombstones WHERE purge<=?", (at,))
        c.execute("DELETE FROM deletions WHERE state='COMPLETED' AND purge<=?", (at,))
        count = 0
        while rows := c.execute(
            "SELECT id FROM events WHERE expires<=? LIMIT 128", (at,)
        ).fetchall():
            for row in rows:
                self._purge(c, at, row[0], "EXPIRED")
                count += 1
        return count

    def _reconcile(self, ids: list[str]) -> None:
        def replay(c: DB, t: str) -> None:
            for eid in ids:
                if c.execute(
                    "SELECT 1 FROM events WHERE id=?", (identifier(eid),)
                ).fetchone():
                    self._purge(c, t, eid, "RESTORE_ERASURE")

        self._run(replay)

    def pending_deletions(self, a: Access, limit: int = 25) -> list[str]:
        scope = self._scope(a, "delete")
        bounded(limit)
        return self._run(
            lambda c, t: [
                r[0]
                for r in c.execute(
                    "SELECT id FROM deletions WHERE scope=? AND state!='COMPLETED' ORDER BY requested,id LIMIT ?",
                    (scope, limit),
                )
            ]
        )

    def request_deletion(self, a: Access, event_id: str) -> str:
        scope = self._scope(a, "delete")
        identifier(event_id)

        return self._run(lambda c, t: self._restrict(c, t, scope, event_id))

    def _restrict(self, c: DB, t: str, scope: str, event_id: str) -> str:
        row = c.execute(
            "SELECT id FROM deletions WHERE scope=? AND event=?", (scope, event_id)
        ).fetchone()
        if row:
            return str(row[0])
        require(
            c.execute(
                "UPDATE events SET state='RESTRICTED',updated=? WHERE id=? AND scope=? AND state='ACTIVE'",
                (t, event_id, scope),
            ).rowcount,
            "NOT_FOUND",
        )
        rid = uuid4().hex
        c.execute(
            "INSERT INTO deletions VALUES(?,?,?,'REQUESTED',?,?,NULL,?)",
            (rid, event_id, scope, t, t, plus(t, self._ttl)),
        )
        self._log(c, t, scope, "REQUESTED")
        return rid

    def deletion_status(self, a: Access, request_id: str) -> str:
        scope = self._scope(a, "delete")
        identifier(request_id)

        def read(c: DB, t: str) -> str:
            row = c.execute(
                "SELECT state FROM deletions WHERE scope=? AND id=?",
                (scope, request_id),
            ).fetchone()
            require(row, "NOT_FOUND")
            return str(row[0])

        return self._run(read)

    def _advance(self, a: Access, rid: str, dest: str, allowed: tuple[str, ...]) -> str:
        scope = self._scope(a, "delete")
        identifier(rid)

        def step(c: DB, t: str) -> str:
            row = c.execute(
                "SELECT state,event FROM deletions WHERE id=? AND scope=?", (rid, scope)
            ).fetchone()
            require(row, "NOT_FOUND")
            state, eid = row
            if state == "COMPLETED" or state == dest:
                return str(state)
            require(state in allowed, "INVALID_TRANSITION")
            require(
                c.execute(
                    "SELECT 1 FROM events WHERE id=? AND scope=? AND state='RESTRICTED'",
                    (eid, scope),
                ).fetchone(),
                "INTEGRITY_ERROR",
            )
            if dest == "COMPLETED":
                self._purge(c, t, eid, dest)
                require(
                    not c.execute("PRAGMA foreign_key_check").fetchone(),
                    "INTEGRITY_ERROR",
                )
            else:
                c.execute(
                    "UPDATE deletions SET state=?,updated=? WHERE id=?", (dest, t, rid)
                )
                self._log(c, t, scope, dest)
            return dest

        return self._run(step)

    def schedule_deletion(self, a: Access, request_id: str) -> str:
        return self._advance(a, request_id, "SCHEDULED", ("REQUESTED", "FAILED"))

    def execute_deletion(self, a: Access, request_id: str) -> str:
        state = self.deletion_status(a, request_id)
        if state in ("REQUESTED", "FAILED"):
            self.schedule_deletion(a, request_id)
        if self._advance(a, request_id, "EXECUTING", ("SCHEDULED",)) == "COMPLETED":
            return "COMPLETED"
        try:
            return self._advance(a, request_id, "COMPLETED", ("EXECUTING",))
        except StorageError as exc:
            try:
                self._advance(a, request_id, "FAILED", ("EXECUTING",))
            except StorageError:
                raise StorageError("DELETION_PENDING") from exc
            raise

    def audit(self, a: Access, limit: int = 25) -> list[dict[str, Any]]:
        scope = self._scope(a, "audit")
        bounded(limit)
        return self._run(
            lambda c, t: [
                dict(r)
                for r in c.execute(
                    "SELECT id,action,at FROM audit WHERE scope=? ORDER BY id DESC LIMIT ?",
                    (scope, limit),
                )
            ]
        )

"""Public SQLite adapter including interaction episodes."""

import re
from typing import Any
from uuid import uuid4

from ..validation import EMSException, instant, utc
from .database import DB
from .events import Events
from .ports import Access, Page, StorageError, require
from .retention import bounded, identifier
from .vault import canonical


def stamp(value: str) -> str:
    try:
        return utc(instant(value))
    except EMSException:
        raise StorageError("INVALID_REQUEST") from None


def label(tag: str) -> str:
    require(type(tag) is str and re.fullmatch("[A-Za-z0-9_-]{1,48}", tag))
    return tag


class SQLiteStore(Events):
    def _verify_snapshot(self, c: DB) -> None:
        """Check surviving payloads before publishing a backup or restored image."""
        super()._verify_snapshot(c)
        for event in c.execute("SELECT * FROM events"):
            self._decode(c, event)
            pending = c.execute(
                "SELECT scope,state FROM deletions WHERE event=?", (event["id"],)
            ).fetchone()
            require(
                (event["state"] == "ACTIVE" and not pending)
                or (
                    event["state"] == "RESTRICTED"
                    and pending
                    and pending[0] == event["scope"]
                    and pending[1] != "COMPLETED"
                ),
                "INTEGRITY_ERROR",
            )
        for prefix, query in (
            ("episode", "SELECT id,tag FROM episodes"),
            ("memory", "SELECT id,body FROM core_records"),
            ("decision", "SELECT event,body FROM core_decisions"),
            ("revision", "SELECT memory,version,entry FROM core_history"),
            ("group", "SELECT episode,version,entry FROM core_episodes"),
        ):
            for row in c.execute(query):
                self._v.read(":".join([prefix, *map(str, row[:-1])]), row[-1])
        for partition, kind, item, n, blob in c.execute(
            """SELECT i.partition,i.kind,i.id,v.revision,v.payload
               FROM insights i JOIN insight_versions v ON i.id=v.item"""
        ):
            result = self._v.read(f"{partition}:{kind}:{item}:{n}", blob)
            require(result["version"] == n and result["id"] == item, "INTEGRITY_ERROR")

    def list_events(
        self,
        a: Access,
        *,
        limit: int = 25,
        cursor: str | None = None,
        start: str | None = None,
        end: str | None = None,
        engine: str = "ERS",
        state: str = "ACTIVE",
        time_field: str = "occurred",
    ) -> Page:
        scope = self._scope(a, "read")
        bounded(limit)
        require(
            engine == "ERS"
            and state in ("ACTIVE", "EXPIRED", "DELETED")
            and type(time_field) is str
            and time_field
            in ("occurred", "created", "ingested", "processed", "expires", "updated")
        )
        lower = stamp(start) if start is not None else ""
        upper = stamp(end) if end is not None else "~"
        require(lower < upper)
        after = ("", "")
        if cursor is not None:
            require(type(cursor) is str and len(cursor) == 60 and cursor[27] == "|")
            after = stamp(cursor[:27]), identifier(cursor[28:])

        def query(c: DB, t: str) -> Page:
            rows = c.execute(
                f"""SELECT * FROM events WHERE scope=? AND state=? AND engine=? AND {time_field}>=? AND {time_field}<?
            AND ({time_field},id)>(?,?) AND NOT EXISTS(SELECT 1 FROM deletions WHERE event=events.id)
            ORDER BY {time_field},id LIMIT ?""",
                (scope, state, engine, lower, upper, *after, limit + 1),
            ).fetchall()
            self._log(c, t, scope, "LIST")
            return Page(
                events=[self._decode(c, r) for r in rows[:limit]],
                next_cursor=rows[limit - 1][time_field] + "|" + rows[limit - 1]["id"]
                if len(rows) > limit
                else None,
            )

        return self._run(query)

    def create_episode(self, a: Access, ids: list[str], tag: str) -> str:
        scope = self._scope(a, "write")
        require(type(ids) is list and 1 <= len(ids) <= 100)
        refs = [identifier(i) for i in ids]
        require(len(refs) == len(set(refs)))
        label(tag)

        def create(c: DB, t: str) -> str:
            rows = [self._row(c, scope, i) for i in refs]
            for r in rows:
                self._decode(c, r)
            times = [r["occurred"] for r in rows]
            eid = uuid4().hex
            payload = self._v.seal("episode:" + eid, canonical([tag, sorted(refs)]))
            c.execute(
                "INSERT INTO episodes VALUES(?,?,?,?,?,?,?,?)",
                (eid, rows[0]["session"], scope, min(times), max(times), t, t, payload),
            )
            c.executemany(
                "INSERT INTO episode_events VALUES(?,?)", [(eid, i) for i in refs]
            )
            self._log(c, t, scope, "CREATE_EPISODE")
            return eid

        return self._run(create)

    def _episode(self, c: DB, scope: str, eid: str) -> dict[str, Any]:
        row = c.execute(
            "SELECT * FROM episodes WHERE id=? AND scope=?", (identifier(eid), scope)
        ).fetchone()
        require(row, "NOT_FOUND")
        tag, refs = self._v.read("episode:" + eid, row["tag"])
        require(
            refs
            == [
                r[0]
                for r in c.execute(
                    "SELECT event FROM episode_events WHERE episode=? ORDER BY event",
                    (eid,),
                )
            ],
            "INTEGRITY_ERROR",
        )
        events = [self._decode(c, self._row(c, scope, i)) for i in refs]
        times = [e["temporal"]["occurred_at"] for e in events]
        require(
            (min(times), max(times)) == (row["start"], row["end"]), "INTEGRITY_ERROR"
        )
        return {
            **{k: row[k] for k in ("id", "start", "end", "created", "updated")},
            "tag": tag,
            "session_id": events[0]["context"]["session_id"],
            "event_refs": refs,
            "context_refs": refs.copy(),
            "state": "ACTIVE",
        }

    def get_episode(self, a: Access, episode_id: str) -> dict[str, Any]:
        scope = self._scope(a, "read")

        def read(c: DB, t: str) -> dict[str, Any]:
            data = self._episode(c, scope, episode_id)
            self._log(c, t, scope, "READ_EPISODE")
            return data

        return self._run(read)

    def update_episode(self, a: Access, episode_id: str, tag: str) -> None:
        scope = self._scope(a, "write")
        label(tag)

        def update(c: DB, t: str) -> None:
            refs = self._episode(c, scope, episode_id)["event_refs"]
            require(
                not c.execute(
                    "SELECT 1 FROM core_episodes WHERE episode=?", (episode_id,)
                ).fetchone(),
                "VERSION_REQUIRED",
            )
            payload = self._v.seal("episode:" + episode_id, canonical([tag, refs]))
            c.execute(
                "UPDATE episodes SET tag=?,updated=? WHERE id=?",
                (payload, t, episode_id),
            )
            self._log(c, t, scope, "UPDATE_EPISODE")

        self._run(update)

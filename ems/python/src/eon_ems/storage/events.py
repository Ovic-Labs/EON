"""Encrypted event projections and deterministic, scoped retrieval."""

from sqlite3 import Row
from typing import Any

from ..contracts import Context, Event, Provenance
from ..core import authorized
from ..validation import validate
from .database import DB, plus
from .ports import Access, Prepared, Receipt, StorageError, require
from .retention import Retention, identifier
from .vault import canonical


class Events(Retention):
    def _fingerprint(self, e: Event) -> str:
        t = e["temporal"]
        return self._v.token(
            "delivery",
            e["provenance"],
            e["context"],
            t["session_start"],
            t["session_end"],
        )

    def _commit(self, a: Access, items: list[Prepared]) -> list[Receipt]:
        scope = self._scope(a, "write")
        session = self._v.token("session", a.grant.session_id)

        def batch(c: DB, t: str) -> list[Receipt]:
            return [self._insert(c, t, a, scope, session, item) for item in items]

        return self._run(batch)

    def _insert(
        self, c: DB, t: str, a: Access, scope: str, session: str, item: Prepared
    ) -> Receipt:
        e = item.event
        eid = e["event_id"]
        p, ctx, times = e["provenance"], e["context"], e["temporal"]
        require(authorized(ctx, a.grant), "EMS_PERMISSION_DENIED")
        source = self._v.token("ERS", p["source_event_id"])
        fp = self._fingerprint(e)
        require(
            not c.execute(
                "SELECT 1 FROM tombstones WHERE source=?", (source,)
            ).fetchone(),
            "ERASED",
        )
        old = c.execute(
            "SELECT event,fingerprint,scope,state FROM source_refs JOIN events ON event=id WHERE source=?",
            (source,),
        ).fetchone()
        if old:
            require(tuple(old)[1:] == (fp, scope, "ACTIVE"), "SOURCE_CONFLICT")
            saved = self._decode(c, self._row(c, scope, old[0]))
            require(self._fingerprint(saved) == fp, "INTEGRITY_ERROR")
            m = c.execute("SELECT id FROM memories WHERE event=?", (old[0],)).fetchone()
            self._log(c, t, scope, "DUPLICATE")
            return Receipt(
                status="DUPLICATE",
                event_id=old[0],
                memory_id=m[0] if m and a.review is True else None,
                disposition=saved["disposition"],
            )
        start, end = times["session_start"], times["session_end"]
        c.execute("INSERT OR IGNORE INTO sessions VALUES(?,?,?)", (session, start, end))
        require(
            tuple(
                c.execute(
                    "SELECT started,ended FROM sessions WHERE id=?", (session,)
                ).fetchone()
            )
            == (start, end),
            "SESSION_CONFLICT",
        )
        c.execute("INSERT OR IGNORE INTO policies VALUES(?)", (self._ttl,))
        body = {k: v for k, v in e.items() if k not in ("context", "provenance")}
        exp = plus(t, self._ttl)
        sig = self._v.token(
            "event", e, item.original_timestamp, item.memory_id, t, exp, self._ttl
        )
        c.execute(
            "INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?,'ACTIVE',?,?,?)",
            (
                eid,
                session,
                scope,
                "ERS",
                e["disposition"],
                times["occurred_at"],
                times["ingested_at"],
                times["processed_at"],
                t,
                t,
                exp,
                self._ttl,
                self._v.seal("event:" + eid, canonical(body)),
                sig,
            ),
        )
        c.execute(
            "INSERT INTO contexts VALUES(?,?,?,?,?)",
            (
                eid,
                ctx["environment"],
                t,
                t,
                self._v.seal("context:" + eid, canonical(ctx)),
            ),
        )
        c.execute("INSERT INTO source_refs VALUES(?,?,?)", (source, eid, fp))
        c.execute(
            "INSERT INTO provenance VALUES(?,?)",
            (
                eid,
                self._v.seal("origin:" + eid, canonical([p, item.original_timestamp])),
            ),
        )
        if item.memory_id:
            c.execute(
                "INSERT INTO memories VALUES(?,?,'REVIEW',?,?)",
                (item.memory_id, eid, t, t),
            )
        c.executemany(
            "INSERT INTO lifecycle(event,state,at) VALUES(?,?,?)",
            [
                (eid, "RECEIVED", times["ingested_at"]),
                (eid, "VALIDATING", times["ingested_at"]),
                (eid, "ACCEPTED", times["processed_at"]),
                (eid, "PENDING_STORAGE", t),
                (eid, "ACTIVE", t),
            ],
        )
        self._log(c, t, scope, "STORED")
        return Receipt(
            status="STORED",
            event_id=eid,
            memory_id=item.memory_id,
            disposition=e["disposition"],
        )

    def _row(self, c: DB, scope: str, eid: str) -> Row:
        row = c.execute(
            "SELECT * FROM events WHERE scope=? AND id=? AND state='ACTIVE' AND NOT EXISTS (SELECT 1 FROM deletions WHERE event=events.id)",
            (scope, identifier(eid)),
        ).fetchone()
        require(row, "NOT_FOUND")
        if not isinstance(row, Row):
            raise StorageError("INTEGRITY_ERROR")
        return row

    def _decode(self, c: DB, r: Row) -> Event:
        eid = r["id"]
        record = c.execute(
            """SELECT contexts.body,provenance.body,source,fingerprint,memories.id,started,ended,contexts.kind
          FROM contexts JOIN provenance ON provenance.event=contexts.id
          JOIN source_refs ON source_refs.event=contexts.id
          JOIN sessions ON sessions.id=? LEFT JOIN memories ON memories.event=contexts.id WHERE contexts.id=?""",
            (r["session"], eid),
        ).fetchone()
        require(record, "INTEGRITY_ERROR")
        e: Event = self._v.read("event:" + eid, r["body"])
        ctx = self._v.read("context:" + eid, record[0])
        p, original = self._v.read("origin:" + eid, record[1])
        e["context"], e["provenance"] = ctx, p
        times = e["temporal"]
        require(
            e["event_id"] == eid
            and r["signature"]
            == self._v.token(
                "event", e, original, record[4], r["created"], r["expires"], r["policy"]
            )
            and self._v.token("scope", ctx["session_id"], ctx["interaction_id"])
            == r["scope"]
            and self._v.token("session", ctx["session_id"]) == r["session"]
            and record[2] == self._v.token("ERS", p["source_event_id"])
            and record[3] == self._fingerprint(e)
            and tuple(record)[5:]
            == (times["session_start"], times["session_end"], ctx["environment"])
            and (r["occurred"], r["ingested"], r["processed"], r["kind"])
            == (
                times["occurred_at"],
                times["ingested_at"],
                times["processed_at"],
                e["disposition"],
            ),
            "INTEGRITY_ERROR",
        )
        return e

    def get_event(self, a: Access, event_id: str) -> Event:
        scope = self._scope(a, "read")

        def read(c: DB, t: str) -> Event:
            e = self._decode(c, self._row(c, scope, event_id))
            self._log(c, t, scope, "READ")
            return e

        return self._run(read)

    def verify(self, a: Access, event_id: str) -> bool:
        validate("Event", self.get_event(a, event_id))
        return True

    def get_context(self, a: Access, event_id: str) -> Context:
        return self.get_event(a, event_id)["context"]

    def get_provenance(self, a: Access, event_id: str) -> Provenance:
        return self.get_event(a, event_id)["provenance"]

    def metadata(self, a: Access, event_id: str) -> dict[str, Any]:
        scope = self._scope(a, "read")

        def info(c: DB, t: str) -> dict[str, Any]:
            r = self._row(c, scope, event_id)
            self._decode(c, r)
            origin = c.execute(
                "SELECT body FROM provenance WHERE event=?", (event_id,)
            ).fetchone()[0]
            return {
                **{
                    k: r[k]
                    for k in ("created", "updated", "expires", "state", "policy")
                },
                "original_timestamp": self._v.read("origin:" + event_id, origin)[1],
            }

        return self._run(info)

    def get_memory(self, a: Access, memory_id: str) -> dict[str, Any]:
        scope = self._scope(a, "read")

        def read(c: DB, t: str) -> dict[str, Any]:
            row = c.execute(
                "SELECT * FROM memories WHERE id=?", (identifier(memory_id),)
            ).fetchone()
            require(row, "NOT_FOUND")
            self._decode(c, self._row(c, scope, row["event"]))
            self._log(c, t, scope, "READ_MEMORY")
            return dict(row, state="ACTIVE")

        return self._run(read)

    def lifecycle(self, a: Access, event_id: str) -> list[dict[str, Any]]:
        scope = self._scope(a, "read")

        def history(c: DB, t: str) -> list[dict[str, Any]]:
            self._row(c, scope, event_id)
            return [
                dict(r)
                for r in c.execute(
                    "SELECT state,at FROM lifecycle WHERE event=? ORDER BY id",
                    (event_id,),
                )
            ]

        return self._run(history)

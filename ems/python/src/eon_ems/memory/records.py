"""SQLite extension. All operations run inside the owning Phase 2 transaction."""

from typing import Any
from uuid import uuid4

from ..storage import Access, SQLiteStore
from ..storage.database import DB
from ..storage.ports import Prepared, require
from ..storage.retention import bounded, identifier
from ..storage.store import label
from ..storage.vault import canonical
from .policy import Data, Policy, encode


class Records:
    def __init__(self, db: SQLiteStore):
        self.db = db
        self.v = db._v

    def request_deletion(self, a: Access, mid: str) -> str:
        """Resolve a lost acknowledgment without making restricted content readable."""
        scope = self.db._scope(a, "delete")
        a.check("read")
        identifier(mid)

        def restrict(c: DB, t: str) -> str:
            prior = c.execute(
                """SELECT d.id FROM deletions d JOIN events e ON e.id=d.event
                   JOIN memories m ON m.event=e.id JOIN core_records r ON r.id=m.id
                   WHERE m.id=? AND e.state='RESTRICTED' AND e.scope=? AND d.scope=e.scope""",
                (mid, scope),
            ).fetchone()
            if prior:
                return str(prior[0])
            record = self._record(c, scope, mid)
            return self.db._restrict(c, t, scope, record["evidence_reference"])

        return self.db._run(restrict)

    def decision(self, a: Access, event_id: str) -> Data:
        scope = self.db._scope(a, "read")

        def read(c: DB, t: str) -> Data:
            self.db._decode(c, self.db._row(c, scope, event_id))
            row = c.execute(
                "SELECT body FROM core_decisions WHERE event=?", (event_id,)
            ).fetchone()
            require(row, "NOT_FOUND")
            result: Data = self.v.read("decision:" + event_id, row[0])
            self.db._log(c, t, scope, "READ_DECISION")
            return result

        return self.db._run(read)

    def _write_history(
        self,
        c: DB,
        t: str,
        scope: str,
        mid: str,
        revision: Data,
        action: str,
        link_id: str | None = None,
    ) -> None:
        self.db._log(c, t, scope, action)
        version = revision["version"]
        change = dict(
            revision,
            action=action,
            updated_at=t,
            last_updated_by_component="EMS",
            link_reference=link_id,
            audit_reference=c.execute("SELECT last_insert_rowid()").fetchone()[0],
        )
        entry = self.v.seal(f"revision:{mid}:{version}", canonical(change))
        c.execute("INSERT INTO core_history VALUES(?,?,?)", (mid, version, entry))

    def form(
        self, a: Access, item: Prepared, decision: Data, policy: Policy, quality: Data
    ) -> Data:
        scope = self.db._scope(a, "write")
        session = self.v.token("session", a.grant.session_id)

        def transaction(c: DB, t: str) -> Data:
            receipt = self.db._insert(c, t, a, scope, session, item)
            eid, mid = receipt["event_id"], receipt["memory_id"]
            if receipt["status"] == "DUPLICATE":
                existing = c.execute(
                    "SELECT id FROM core_records WHERE id=?", (mid,)
                ).fetchone()
                if existing and mid:
                    self._record(c, scope, mid)
                return dict(
                    decision,
                    decision="DUPLICATE_EVENT",
                    reason="EXACT_REDELIVERY",
                    candidate_id=None,
                    memory_id=mid if existing else None,
                    event_id=eid,
                    storage="DUPLICATE",
                )
            stored = dict(decision, event_id=eid, memory_id=mid, storage="STORED")
            c.execute(
                "INSERT INTO core_decisions VALUES(?,?)",
                (eid, self.v.seal("decision:" + eid, canonical(stored))),
            )
            if mid:
                data = encode(item.event, quality, policy, t)
                data.update(memory_id=mid, created_at=t, evidence_reference=eid)
                c.execute(
                    "INSERT INTO core_records VALUES(?,1,'ACTIVE',?,?,?,?,?)",
                    (
                        mid,
                        self.v.token("category", data["observation_category"]),
                        data["observation_type"],
                        t,
                        t,
                        self.v.seal("memory:" + mid, canonical(data)),
                    ),
                )
                c.executemany(
                    "INSERT INTO core_channels VALUES(?,?)",
                    [(mid, k) for k in data["source_modality"]],
                )
                self._write_history(
                    c,
                    t,
                    scope,
                    mid,
                    dict(
                        version=1,
                        memory_status="ACTIVE",
                        tag=None,
                        context_tag=None,
                        context_level=None,
                        context_version=1,
                    ),
                    "FORMED",
                )
                self._record(c, scope, mid)
            else:
                self.db._log(c, t, scope, "DIAGNOSTIC")
            return stored

        return self.db._run(transaction)

    def _event(self, c: DB, scope: str, mid: str) -> str:
        r = c.execute(
            """SELECT m.event FROM memories m JOIN core_records r ON r.id=m.id JOIN events e ON e.id=m.event
            WHERE m.id=? AND e.scope=? AND e.state='ACTIVE' AND NOT EXISTS(SELECT 1 FROM deletions WHERE event=e.id)""",
            (identifier(mid), scope),
        ).fetchone()
        require(r, "NOT_FOUND")
        return str(r[0])

    def _revision(self, c: DB, mid: str, n: int) -> Data:
        row = c.execute(
            "SELECT entry FROM core_history WHERE memory=? AND version=?", (mid, n)
        ).fetchone()
        require(row, "INTEGRITY_ERROR")
        result: Data = self.v.read(f"revision:{mid}:{n}", row[0])
        require(result["version"] == n, "INTEGRITY_ERROR")
        return result

    def _memberships(self, c: DB, mid: str, eid: str) -> list[str]:
        return [
            r[0]
            for r in c.execute(
                """SELECT ee.episode FROM episode_events ee WHERE ee.event=?
            AND EXISTS(SELECT 1 FROM core_episodes WHERE episode=ee.episode)
            AND NOT EXISTS (SELECT 1 FROM episode_events x JOIN events e ON e.id=x.event WHERE x.episode=ee.episode AND e.state!='ACTIVE')
            ORDER BY ee.episode""",
                (eid,),
            )
        ]

    def _record(self, c: DB, scope: str, mid: str) -> Data:
        eid = self._event(c, scope, mid)
        row = self.db._row(c, scope, eid)
        e = self.db._decode(c, row)
        r = c.execute("SELECT * FROM core_records WHERE id=?", (mid,)).fetchone()
        data: Data = self.v.read("memory:" + mid, r["body"])
        revision = self._revision(c, mid, r["version"])
        auth = c.execute(
            "SELECT body FROM core_decisions WHERE event=?", (eid,)
        ).fetchone()
        require(auth, "INTEGRITY_ERROR")
        decision = self.v.read("decision:" + eid, auth[0])
        channels = [
            x[0]
            for x in c.execute(
                "SELECT channel FROM core_channels WHERE memory=? ORDER BY channel",
                (mid,),
            )
        ]
        require(
            data["memory_id"] == decision["memory_id"] == mid
            and data["evidence_reference"] == eid
            and data["created_at"] == r["created"]
            and revision["updated_at"] == r["updated"]
            and revision["memory_status"] == r["status"]
            and data["source_modality"] == channels == sorted(e["contributors"])
            and r["category"] == self.v.token("category", e["reported_category"])
            and r["classification"] == data["observation_type"]
            and c.execute(
                "SELECT max(version) FROM core_history WHERE memory=?", (mid,)
            ).fetchone()[0]
            == r["version"],
            "INTEGRITY_ERROR",
        )
        ctx = e["context"]
        return dict(
            **data,
            **revision,
            decision=decision,
            evidence=e,
            observation_timestamp=e["temporal"]["occurred_at"],
            source_event_id=e["correlation_id"],
            source_engine="ERS",
            source_engine_version=e["provenance"]["source_version"],
            session_id=ctx["session_id"],
            interaction_id=ctx["interaction_id"],
            context_schema_version=ctx["schema_version"],
            context_references=[eid],
            episode_ids=self._memberships(c, mid, eid),
            retention_policy_id=row["policy"],
            expires_at=row["expires"],
            lifecycle_state=row["state"],
            deleted_at=None,
            deletion_status=None,
        )

    def _links(self, c: DB, scope: str, mid: str) -> list[Data]:
        links = []
        for r in c.execute(
            """SELECT l.* FROM core_links l JOIN memories m ON m.id=l.target JOIN events e ON e.id=m.event
           WHERE l.owner=? AND e.state='ACTIVE' AND e.scope=? ORDER BY l.id""",
            (mid, scope),
        ):
            require(
                self.v.token("link", r["id"], mid, r["target"], r["kind"])
                == r["signature"],
                "INTEGRITY_ERROR",
            )
            eid = self._event(c, scope, r["target"])
            e = self.db._decode(c, self.db._row(c, scope, eid))
            links.append(
                dict(
                    link_id=r["id"],
                    target=r["target"],
                    kind=r["kind"],
                    source_event_id=e["correlation_id"],
                    context_reference=eid,
                    resolution="UNRESOLVED" if r["kind"] == "CONTRADICTS" else None,
                )
            )
        return links

    def read(
        self, a: Access, mid: str, view: str = "memory", after: int = 0, limit: int = 25
    ) -> Any:
        scope = self.db._scope(a, "read")
        bounded(limit)
        require(type(after) is int and 0 <= after < 2**31)

        def transaction(c: DB, t: str) -> Any:
            record = self._record(c, scope, mid)
            self.db._log(c, t, scope, "READ_CORE")
            if view == "history":
                return [
                    self._revision(c, mid, i)
                    for i in range(after + 1, min(record["version"], after + limit) + 1)
                ]
            if view == "associations":
                return self._links(c, scope, mid)[after : after + limit]
            if view == "context":
                return dict(
                    original=record["evidence"]["context"],
                    tag=record["context_tag"],
                    level=record["context_level"],
                    version=record["context_version"],
                    origin="AUTHORIZED_HOST",
                    references=[
                        x for x in self._links(c, scope, mid) if x["kind"] == "CONTEXT"
                    ],
                )
            return record

        return self.db._run(transaction)

    def revise(self, a: Access, mid: str, expected: int, changes: Data) -> Data:
        scope = self.db._scope(a, "write")
        require(
            type(expected) is int
            and expected >= 1
            and set(changes)
            in (
                {"tag"},
                {"memory_status"},
                {"context_tag", "context_level"},
                {"kind", "target"},
                {"unlink"},
            )
        )

        def transaction(c: DB, t: str) -> Data:
            record = self._record(c, scope, mid)
            require(record["version"] == expected, "VERSION_CONFLICT")
            require(record["updated_at"] <= t, "TEMPORAL_CONFLICT")
            rev = {
                k: record[k]
                for k in (
                    "memory_status",
                    "tag",
                    "context_tag",
                    "context_level",
                    "context_version",
                )
            }
            link = None
            action = "METADATA_UPDATED"
            if "memory_status" in changes:
                new = changes["memory_status"]
                require(
                    new in ("ACTIVE", "ARCHIVED") and new != rev["memory_status"],
                    "INVALID_TRANSITION",
                )
                rev["memory_status"] = new
                action = new
            elif "tag" in changes:
                rev["tag"] = label(changes["tag"])
            elif "context_tag" in changes:
                require(
                    changes["context_level"] in ("SESSION", "INTERACTION"),
                    "INVALID_CONTEXT",
                )
                rev.update(
                    context_level=changes["context_level"],
                    context_tag=label(changes["context_tag"]),
                    context_version=rev["context_version"] + 1,
                )
                action = "CONTEXT_UPDATED"
            elif "unlink" in changes:
                link = identifier(changes["unlink"])
                require(
                    c.execute(
                        "DELETE FROM core_links WHERE id=? AND owner=?", (link, mid)
                    ).rowcount,
                    "NOT_FOUND",
                )
                action = "UNLINKED"
            else:
                kind, target = changes["kind"], identifier(changes["target"])
                require(
                    kind in ("RELATED", "CONTRADICTS", "CONTEXT") and mid != target,
                    "INVALID_RELATION",
                )
                self._record(c, scope, target)
                require(
                    not c.execute(
                        "SELECT 1 FROM core_links WHERE owner=? AND target=? AND kind=?",
                        (mid, target, kind),
                    ).fetchone(),
                    "ASSOCIATION_CONFLICT",
                )
                require(
                    c.execute(
                        "SELECT count(*) FROM core_links WHERE owner=?", (mid,)
                    ).fetchone()[0]
                    < 100,
                    "LINK_LIMIT",
                )
                link = uuid4().hex
                c.execute(
                    "INSERT INTO core_links VALUES(?,?,?,?,?)",
                    (
                        link,
                        mid,
                        target,
                        kind,
                        self.v.token("link", link, mid, target, kind),
                    ),
                )
                action = "LINKED_" + kind
            rev["version"] = expected + 1
            require(
                c.execute(
                    "UPDATE core_records SET version=version+1,status=?,updated=? WHERE id=? AND version=?",
                    (rev["memory_status"], t, mid, expected),
                ).rowcount,
                "VERSION_CONFLICT",
            )
            self._write_history(c, t, scope, mid, rev, action, link)
            return dict(memory_id=mid, version=expected + 1, link_id=link)

        return self.db._run(transaction)

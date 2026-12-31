"""One bounded, authorization-scoped read/write snapshot per operation."""

from time import perf_counter
from typing import Any
from uuid import uuid4

from ..memory import MemoryEngine
from ..storage import Access, StorageError
from ..storage.database import DB
from ..storage.ports import require
from ..storage.retention import bounded, identifier
from ..storage.vault import canonical
from .rules import VERSION, Config, Data, contextual, evidence, shifted, stamp


class Snapshot:
    def __init__(
        self, core: MemoryEngine, grants: tuple[Access, ...], cfg: Config, c: DB, t: str
    ):
        self.core, self.c, self.t, self.cfg = core, c, t, cfg
        self.db = core.store
        self.v = self.db._v
        self.scopes = {self.db._scope(a, "read"): a for a in grants}
        require(0 < len(self.scopes) == len(grants) <= 16, "EMS_PERMISSION_DENIED")
        self.partition = self.v.token("partition", sorted(self.scopes))
        self.deadline = perf_counter() + cfg.timeout_ms / 1000
        self.cache: dict[str, Data] = {}
        self.counters: dict[str, int] = {}

    def check(self) -> None:
        require(perf_counter() < self.deadline, "QUERY_TIMEOUT")

    def write(self) -> None:
        for a in self.scopes.values():
            a.check("write")

    def count(self, name: str, n: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + n

    def get(self, mid: str) -> Data:
        self.check()
        identifier(mid)
        if mid in self.cache:
            return self.cache[mid]
        row = self.c.execute(
            """SELECT e.scope,p.body FROM events e JOIN memories m ON m.event=e.id JOIN provenance p ON p.event=e.id
             WHERE m.id=? AND e.state='ACTIVE'""",
            (mid,),
        ).fetchone()
        require(row and row[0] in self.scopes, "NOT_FOUND")
        m = self.core.repo._record(self.c, row[0], mid)
        m["original_timestamp"] = self.v.read(
            "origin:" + m["evidence_reference"], row[1]
        )[1]
        m["_links"] = self.core.repo._links(self.c, row[0], mid)
        require(len(self.cache) < self.cfg.cap * 2 + 16, "RANGE_TOO_WIDE")
        self.cache[mid] = m
        return m

    def select(
        self,
        *,
        start: str | None = None,
        end: str | None = None,
        session_id: str | None = None,
        interaction_id: str | None = None,
        episode_id: str | None = None,
        category: str | None = None,
        modality: str | None = None,
        authorized_context: Data | None = None,
        active_only: bool = False,
        after: str | None = None,
        take: int | None = None,
    ) -> list[Data]:
        lo = stamp(start) if start is not None else ""
        hi = stamp(end) if end is not None else "~"
        require(lo < hi and type(active_only) is bool, "INVALID_TIME")
        scopes = [
            k
            for k, a in self.scopes.items()
            if (session_id is None or a.grant.session_id == session_id)
            and (interaction_id is None or a.grant.interaction_id == interaction_id)
        ]
        require(scopes, "EMS_PERMISSION_DENIED")
        cursor = ("", "")
        if after is not None:
            require(type(after) is str and len(after) == 60 and after[27] == "|")
            cursor = stamp(after[:27]), identifier(after[28:])
        if episode_id is not None:
            identifier(episode_id)
            row = self.c.execute(
                "SELECT scope FROM episodes WHERE id=?", (episode_id,)
            ).fetchone()
            require(row and row[0] in scopes, "NOT_FOUND")
            self.core.repo._group(self.c, row[0], episode_id)
        if category is not None:
            require(type(category) is str and 0 < len(category) <= 128)
        if modality is not None:
            require(modality in ("vision", "audio", "video"))
        if authorized_context is not None:
            require(
                type(authorized_context) is dict
                and authorized_context
                and set(authorized_context) <= set(self.cfg.context_fields)
                and all(
                    type(x) is str and 0 < len(x) <= 128
                    for x in authorized_context.values()
                )
            )
        cap = self.cfg.cap
        qs = ",".join("?" for _ in scopes)
        sql = f"""SELECT m.id FROM events e INDEXED BY scoped_history JOIN memories m ON m.event=e.id JOIN core_records r ON r.id=m.id
        WHERE e.scope IN ({qs}) AND e.state='ACTIVE' AND e.occurred>=? AND e.occurred<? AND (e.occurred,e.id)>(?,?)"""
        values: list[Any] = [*scopes, lo, hi, *cursor]
        if active_only:
            sql += " AND r.status='ACTIVE'"
        if category is not None:
            sql += " AND r.category=?"
            values.append(self.v.token("category", category))
        if modality is not None:
            sql += " AND EXISTS(SELECT 1 FROM core_channels WHERE memory=m.id AND channel=?)"
            values.append(modality)
        if episode_id is not None:
            sql += " AND EXISTS(SELECT 1 FROM episode_events WHERE event=e.id AND episode=?)"
            values.append(episode_id)
        rows = self.c.execute(
            sql + " ORDER BY e.occurred,e.id LIMIT ?", (*values, cap + 1)
        )
        found = []
        for i, r in enumerate(rows):
            require(i < cap, "RANGE_TOO_WIDE")
            m = self.get(r[0])
            if (
                authorized_context
                and contextual(m, authorized_context, self.cfg)["score"] != 1
            ):
                continue
            if (
                authorized_context
                and contextual(m, authorized_context, self.cfg)["missing"]
            ):
                continue
            found.append(m)
            if take and len(found) >= take:
                break
        return found

    def window(self, name: str, at: str | None) -> Data:
        upper = self.t if at is None else stamp(at)
        return dict(start=shifted(upper, -self.cfg.seconds(name)), end=upper)

    def lookup(self, kind: str, key: Any) -> str | None:
        row = self.c.execute(
            "SELECT id FROM insights WHERE partition=? AND kind=? AND identity=?",
            (self.partition, kind, self.v.token("identity", key)),
        ).fetchone()
        return str(row[0]) if row else None

    def load(self, item: str, kind: str, revision: int | None = None) -> Data:
        row = self.c.execute(
            "SELECT revision FROM insights WHERE id=? AND kind=? AND partition=?",
            (identifier(item), kind, self.partition),
        ).fetchone()
        require(row, "NOT_FOUND")
        n = revision if revision is not None else row[0]
        require(type(n) is int and 1 <= n <= row[0])
        refs = self.c.execute(
            """SELECT e.state,e.scope FROM insight_evidence x JOIN memories m ON m.id=x.memory JOIN events e ON e.id=m.event WHERE x.item=?""",
            (item,),
        ).fetchall()
        require(
            refs and all(r[0] == "ACTIVE" and r[1] in self.scopes for r in refs),
            "NOT_FOUND",
        )
        payload = self.c.execute(
            "SELECT payload FROM insight_versions WHERE item=? AND revision=?",
            (item, n),
        ).fetchone()
        require(payload, "INTEGRITY_ERROR")
        result: Data = self.v.read(f"{self.partition}:{kind}:{item}:{n}", payload[0])
        require(result["version"] == n and result["id"] == item, "INTEGRITY_ERROR")
        return result

    def page(
        self, kind: str, limit: int, after: str | None = None, member: str | None = None
    ) -> Data:
        bounded(limit)
        key = identifier(after) if after is not None else ""
        query = "SELECT id FROM insights WHERE kind=? AND partition=? AND id>?"
        args: list[Any] = [kind, self.partition, key]
        if member is not None:
            self.get(member)
            query += " AND id IN (SELECT item FROM insight_evidence WHERE memory=?)"
            args.append(member)
        rows = self.c.execute(
            query + " ORDER BY id LIMIT ?", (*args, limit + 1)
        ).fetchall()
        items = []
        for r in rows[:limit]:
            try:
                items.append(self.load(r[0], kind))
            except StorageError as exc:
                if exc.code != "NOT_FOUND":
                    raise
        return dict(
            items=items, next_cursor=rows[limit - 1][0] if len(rows) > limit else None
        )

    def save(
        self,
        kind: str,
        key: Any,
        data: Data,
        sources: list[Data],
        prior: Data | None = None,
    ) -> Data:
        self.write()
        require(
            sources
            or (kind == "pattern" and prior and data.get("status") == "INVALIDATED"),
            "MISSING_EVIDENCE",
        )
        n = 1 if not prior else prior["version"] + 1
        item = prior["id"] if prior else uuid4().hex
        if prior:
            require(
                self.c.execute(
                    "UPDATE insights SET revision=?,updated=? WHERE id=? AND partition=? AND revision=?",
                    (n, self.t, item, self.partition, n - 1),
                ).rowcount,
                "VERSION_CONFLICT",
            )
        else:
            require(not self.lookup(kind, key), "DUPLICATE_INSIGHT")
            self.c.execute(
                "INSERT INTO insights VALUES(?,?,?,?,?,?,?)",
                (
                    item,
                    self.partition,
                    kind,
                    self.v.token("identity", key),
                    n,
                    self.t,
                    self.t,
                ),
            )
        self.c.executemany(
            "INSERT OR IGNORE INTO insight_evidence VALUES(?,?)",
            [(item, m["memory_id"]) for m in sources],
        )
        require(
            self.c.execute(
                "SELECT count(*) FROM insight_evidence WHERE item=?", (item,)
            ).fetchone()[0]
            <= 512,
            "HISTORY_LIMIT",
        )
        audit = []
        for scope in self.scopes:
            self.db._log(self.c, self.t, scope, "EMS4_" + kind.upper())
            audit.append(self.c.execute("SELECT last_insert_rowid()").fetchone()[0])
        result = dict(
            data,
            id=item,
            kind=kind,
            algorithm_version=VERSION,
            version=n,
            created_at=prior["created_at"] if prior else self.t,
            updated_at=self.t,
            audit_references=audit,
            evidence=[evidence(m) for m in sources],
            memory_ids=[m["memory_id"] for m in sources],
        )
        result[kind + "_id"] = item
        self.c.execute(
            "INSERT INTO insight_versions VALUES(?,?,?)",
            (
                item,
                n,
                self.v.seal(f"{self.partition}:{kind}:{item}:{n}", canonical(result)),
            ),
        )
        return result

    def sources(self, item: Data) -> list[Data]:
        return [self.get(k) for k in item["memory_ids"]]

    def current(self, item: Data) -> bool:
        src = self.sources(item)
        return (
            all(m["memory_status"] == "ACTIVE" for m in src)
            and [evidence(m) for m in src] == item["evidence"]
        )

"""Time-ordered memory queries and explicit interaction groups."""

from uuid import uuid4

from ..storage import Access
from ..storage.database import DB
from ..storage.ports import require
from ..storage.retention import bounded, identifier
from ..storage.store import label, stamp
from ..storage.vault import canonical
from .policy import CHANNELS, Data
from .records import Records


class MemoryRepository(Records):
    def query(
        self,
        a: Access,
        *,
        session_id: str | None = None,
        interaction_id: str | None = None,
        source_event_id: str | None = None,
        category: str | None = None,
        modality: str | None = None,
        episode_id: str | None = None,
        context_id: str | None = None,
        status: str | None = None,
        start: str | None = None,
        end: str | None = None,
        limit: int = 25,
        cursor: str | None = None,
    ) -> Data:
        scope = self.db._scope(a, "read")
        bounded(limit)
        require(
            (session_id is None or session_id == a.grant.session_id)
            and (interaction_id is None or interaction_id == a.grant.interaction_id),
            "EMS_PERMISSION_DENIED",
        )
        lo = stamp(start) if start is not None else ""
        hi = stamp(end) if end is not None else "~"
        require(lo < hi)
        after = ("", "")
        if cursor is not None:
            require(type(cursor) is str and len(cursor) == 60 and cursor[27] == "|")
            after = stamp(cursor[:27]), identifier(cursor[28:])
        clauses = [
            "e.scope=?",
            "e.state='ACTIVE'",
            "e.occurred>=?",
            "e.occurred<?",
            "(e.occurred,e.id)>(?,?)",
        ]
        params: list[object] = [scope, lo, hi, *after]
        if source_event_id is not None:
            identifier(source_event_id)
            clauses.append("s.source=?")
            params.append(self.v.token("ERS", source_event_id))
        if modality is not None:
            require(type(modality) is str and modality in CHANNELS)
            clauses.append(
                "EXISTS (SELECT 1 FROM core_channels WHERE memory=m.id AND channel=?)"
            )
            params.append(modality)
        if status is not None:
            require(status in ("ACTIVE", "ARCHIVED"))
            clauses.append("r.status=?")
            params.append(status)
        if category is not None:
            require(type(category) is str and 0 < len(category) <= 128)
            clauses.append("r.category=?")
            params.append(self.v.token("category", category))
        if context_id is not None:
            clauses.append("""(e.id=? OR EXISTS(SELECT 1 FROM core_links l JOIN memories x ON x.id=l.target
                JOIN events z ON x.event=z.id WHERE l.owner=m.id AND l.kind='CONTEXT' AND z.id=? AND z.scope=e.scope AND z.state='ACTIVE'))""")
            params.extend([identifier(context_id), context_id])
        if episode_id is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM episode_events WHERE event=e.id AND episode=?)"
            )
            params.append(identifier(episode_id))

        def read(c: DB, t: str) -> Data:
            if episode_id:
                self._group(c, scope, episode_id)
            rows = c.execute(
                """SELECT m.id,e.occurred,e.id FROM events e JOIN memories m ON e.id=m.event JOIN core_records r ON r.id=m.id
              JOIN source_refs s ON s.event=e.id WHERE """
                + " AND ".join(clauses)
                + " ORDER BY e.occurred,e.id LIMIT ?",
                (*params, limit + 1),
            ).fetchall()
            self.db._log(c, t, scope, "LIST_CORE")
            return dict(
                memories=[self._record(c, scope, r[0]) for r in rows[:limit]],
                next_cursor=rows[limit - 1][1] + "|" + rows[limit - 1][2]
                if len(rows) > limit
                else None,
            )

        return self.db._run(read)

    def _group(self, c: DB, scope: str, episode_id: str) -> Data:
        group = self.db._episode(c, scope, episode_id)
        rows = c.execute(
            """SELECT e.id,m.id,e.occurred FROM episode_events x JOIN events e ON e.id=x.event
           JOIN memories m ON e.id=m.event JOIN core_records r ON r.id=m.id WHERE x.episode=? ORDER BY e.occurred,e.id""",
            (episode_id,),
        ).fetchall()
        history = [
            self.v.read(f"group:{episode_id}:{r[0]}", r[1])
            for r in c.execute(
                "SELECT version,entry FROM core_episodes WHERE episode=? ORDER BY version",
                (episode_id,),
            )
        ]
        require(history, "NOT_FOUND")
        keys = [r[0] for r in rows]
        require(
            len(keys) == len(group["event_refs"])
            and history[-1]["event_refs"] == keys
            and history[-1]["tag"] == group["tag"]
            and history[-1]["version"] == len(history),
            "INTEGRITY_ERROR",
        )
        return dict(
            group,
            event_refs=keys,
            context_refs=keys,
            memory_ids=[r[1] for r in rows],
            history=history,
            version=len(history),
        )

    def group(self, a: Access, episode_id: str) -> Data:
        scope = self.db._scope(a, "read")

        def read(c: DB, t: str) -> Data:
            self.db._log(c, t, scope, "READ_GROUP")
            return dict(
                self._group(c, scope, episode_id), interaction_id=a.grant.interaction_id
            )

        return self.db._run(read)

    def edit_group(
        self,
        a: Access,
        ids: list[str],
        tag: str | None,
        episode_id: str | None = None,
        expected: int = 0,
    ) -> Data:
        scope = self.db._scope(a, "write")
        require(type(ids) is list and len(ids) <= 100 and type(expected) is int)
        mids = [identifier(x) for x in ids]
        if tag is not None:
            label(tag)
        if episode_id is not None:
            identifier(episode_id)
        else:
            require(expected == 0 and tag is not None)

        def write(c: DB, t: str) -> Data:
            refs = [self._event(c, scope, m) for m in mids]
            key = episode_id or uuid4().hex
            name = tag
            if episode_id:
                group = self._group(c, scope, key)
                require(group["version"] == expected, "VERSION_CONFLICT")
                require(t >= group["updated"], "TEMPORAL_CONFLICT")
                refs.extend(group["event_refs"])
                name = tag or group["tag"]
            require(
                (mids or tag)
                and 1 <= len(refs) <= 100
                and len(set(refs)) == len(refs)
                and expected < 100,
                "INVALID_MEMBERSHIP",
            )
            rows = [self.db._row(c, scope, i) for i in refs]
            rows.sort(key=lambda r: (r["occurred"], r["id"]))
            ordered = [r["id"] for r in rows]
            payload = self.v.seal("episode:" + key, canonical([name, sorted(refs)]))
            if episode_id:
                c.execute(
                    "UPDATE episodes SET start=?,end=?,updated=?,tag=? WHERE id=?",
                    (rows[0]["occurred"], rows[-1]["occurred"], t, payload, key),
                )
            else:
                c.execute(
                    "INSERT INTO episodes VALUES(?,?,?,?,?,?,?,?)",
                    (
                        key,
                        rows[0]["session"],
                        scope,
                        rows[0]["occurred"],
                        rows[-1]["occurred"],
                        t,
                        t,
                        payload,
                    ),
                )
            c.executemany(
                "INSERT INTO episode_events VALUES(?,?)",
                [(key, i) for i in refs[: len(mids)]],
            )
            change = dict(tag=name, event_refs=ordered, version=expected + 1, at=t)
            c.execute(
                "INSERT INTO core_episodes VALUES(?,?,?)",
                (
                    key,
                    expected + 1,
                    self.v.seal(f"group:{key}:{expected + 1}", canonical(change)),
                ),
            )
            self.db._log(
                c, t, scope, "GROUP_UPDATED" if episode_id else "GROUP_CREATED"
            )
            return dict(
                self._group(c, scope, key), interaction_id=a.grant.interaction_id
            )

        return self.db._run(write)

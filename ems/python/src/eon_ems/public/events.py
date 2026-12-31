"""Bounded post-commit notifications. Cursors are scoped opaque event IDs."""

from collections import deque
from threading import Lock
from time import perf_counter
from uuid import uuid4

from ..memory import MemoryEngine
from ..storage.database import DB
from ..storage.ports import require
from ..validation import utc
from .auth import Principal
from .contract import NOTIFY, VERSION, Data, valid


class Feed:
    def __init__(self, core: MemoryEngine):
        self.core = core
        self.lock = Lock()
        self.rows: deque[tuple[tuple[str, str], float, Data]] = deque(maxlen=512)

    def trim(self, removed: str | None = None) -> None:
        # Keep only a cursor marker for a restricted source so readers can resume.
        with self.lock:
            now = perf_counter()
            while self.rows and now - self.rows[0][1] >= 60:
                self.rows.popleft()
            if removed is not None:
                for i, (scope, t, x) in enumerate(self.rows):
                    if removed in x.get("memory_ids", ()):
                        self.rows[i] = (scope, t, {"event_id": x["event_id"]})

    def publish(
        self, p: Principal, op: str, args: Data, result: Data, rid: str
    ) -> None:
        self.trim(args["memory_id"] if op == "request_deletion" else None)
        if op not in NOTIFY:
            return
        if op == "create_memory" and (
            not result.get("memory_id") or result["storage"] != "STORED"
        ):
            return
        if (
            op
            in (
                "detect_observation_patterns",
                "analyze_temporal_patterns",
                "recalculate_pattern",
            )
            and result.get("qualification") != "QUALIFIED"
        ):
            return
        if op == "execute_deletion" and result["status"] != "COMPLETED":
            return
        changes = result.get("items", [result])
        with self.lock:
            for x in changes:
                mid = x.get("memory_id") or args.get("memory_id")
                ids = x.get("memory_ids") or ([mid] if mid else [])
                key = x.get("id") or mid or args.get("deletion_id")
                if not key:
                    continue
                event = dict(
                    event_id=uuid4().hex,
                    event_type="ems." + NOTIFY[op],
                    schema_version=VERSION,
                    timestamp=utc(self.core.clock()),
                    source_engine="EMS",
                    identity=p.identity,
                    correlation_id=rid,
                    memory_ids=ids,
                    reference=key,
                )
                require(valid("event", event), "EMS_INTERNAL_ERROR")
                self.rows.append((p.scope, perf_counter(), event))

    def page(self, p: Principal, cursor: str | None = None, limit: int = 25) -> Data:
        with self.lock:
            live = [
                x
                for scope, t, x in self.rows
                if scope == p.scope and perf_counter() - t < 60
            ]
        if cursor is not None:
            matches = [i for i, x in enumerate(live) if x["event_id"] == cursor]
            require(matches, "EMS_CURSOR_EXPIRED")
            live = live[matches[0] + 1 :]
        live = [x for x in live if "memory_ids" in x]
        rows = live[:limit]
        db = self.core.store
        scope = db._scope(p.access, "read")

        def filter_rows(c: DB, t: str) -> list[Data]:
            visible: set[str] = set()
            ids = list({mid for row in rows for mid in row["memory_ids"]})
            for start in range(0, len(ids), 256):
                batch = ids[start : start + 256]
                slots = ",".join("?" for _ in batch)
                visible.update(
                    x[0]
                    for x in c.execute(
                        f"""SELECT m.id FROM memories m
                 JOIN events e ON e.id=m.event WHERE e.state='ACTIVE' AND e.scope=? AND m.id IN ({slots})""",
                        (scope, *batch),
                    )
                )
            db._log(c, t, scope, "POLL_EVENTS")
            return [row for row in rows if set(row["memory_ids"]) <= visible]

        out = db._run(filter_rows)
        return dict(
            items=out,
            next_cursor=rows[-1]["event_id"] if rows else cursor,
            more=len(live) > limit,
            delivery="BEST_EFFORT",
        )

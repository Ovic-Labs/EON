"""Internal API for the trusted EMS host."""

import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from threading import Lock
from time import perf_counter_ns
from typing import Any
from uuid import uuid4

from ..storage import Access, Delivery, Intake, SQLiteStore, StorageError
from ..storage.ports import require
from ..storage.retention import identifier
from ..validation import EMSException, strict_json, utc
from .policy import Data, Policy, eligibility, quality_metrics
from .repository import MemoryRepository

REASONS = {
    "EMS_EVENT_ABSTAINED": "INELIGIBLE_ABSTAINED",
    "EMS_INSUFFICIENT_EVIDENCE": "INELIGIBLE_INSUFFICIENT_EVIDENCE",
    "EMS_MODEL_UNAVAILABLE": "INELIGIBLE_MODEL_UNAVAILABLE",
    "EMS_MODALITY_UNAVAILABLE": "INELIGIBLE_MODALITY_UNAVAILABLE",
    "EMS_SCHEMA_VERSION_UNSUPPORTED": "REJECTED_SCHEMA_MISMATCH",
    "EMS_ERS_SCHEMA_MISMATCH": "REJECTED_SCHEMA_MISMATCH",
    "EMS_PROCESSING_ERROR": "PROCESSING_FAILED",
    "EMS_ERS_CONNECTION_ERROR": "PROCESSING_FAILED",
    "EMS_INTERNAL_ERROR": "PROCESSING_FAILED",
    "SOURCE_CONFLICT": "SOURCE_CONFLICT",
    "ERASED": "REJECTED_ERASED",
    "EMS_PERMISSION_DENIED": "REJECTED_UNAUTHORIZED",
}
FAILURES = {
    "INTEGRITY_ERROR",
    "STORAGE_UNAVAILABLE",
    "STORAGE_BUSY",
    "DELETION_PENDING",
}
FILTERS = {
    "session_id",
    "interaction_id",
    "category",
    "modality",
    "episode_id",
    "context_id",
    "source_event_id",
    "start",
    "end",
    "cursor",
    "limit",
    "status",
}


DEFAULT_POLICY = Policy()


class MemoryEngine:
    def __init__(self, store: SQLiteStore, policy: Policy = DEFAULT_POLICY):
        require(type(policy) is Policy)
        self.store = store
        self.policy = policy
        self.repo = MemoryRepository(store)
        self.clock = store._clock
        self._counts: Counter[str] = Counter()
        self._lock = Lock()

    def _count(self, *names: str) -> None:
        with self._lock:
            self._counts.update(names)

    def _run(
        self,
        op: str,
        fn: Callable[[], Any],
        key: str | None = None,
        decision: Data | None = None,
    ) -> Data:
        start = perf_counter_ns()
        trace = uuid4().hex
        result = None
        code = None
        status = "OK"
        self._count("operations", op)
        try:
            result = fn()
            if decision is not None:
                outcome = result["decision"]
                if outcome == "DUPLICATE_EVENT":
                    self._count("duplicates")
                    status = (
                        "MEMORY_ALREADY_EXISTS"
                        if result.get("memory_id")
                        else "EVENT_ALREADY_EXISTS"
                    )
                elif outcome.startswith("ELIGIBLE"):
                    self._count("eligible")
                    if op == "received":
                        self._count("created")
                        status = (
                            "MEMORY_CREATED_WITH_UNCERTAINTY"
                            if outcome.endswith("UNCERTAINTY")
                            else "MEMORY_CREATED"
                        )
                    else:
                        status = outcome
                else:
                    status = "EVENT_INELIGIBLE"
                    if outcome == "INELIGIBLE_PROCESSING_ERROR":
                        status = "MEMORY_PROCESSING_FAILED"
                        code = "EMS_PROCESSING_ERROR"
            if op == "update":
                self._count("updated")
        except StorageError as exc:
            code = exc.code
            if code in FAILURES:
                self._count("storage_failures")
                status = (
                    "STORAGE_UNAVAILABLE"
                    if code in ("STORAGE_UNAVAILABLE", "STORAGE_BUSY")
                    else "MEMORY_PROCESSING_FAILED"
                )
            else:
                status = "FAILED"
            if decision is not None:
                outcome = (
                    "PROCESSING_FAILED"
                    if code in FAILURES
                    else REASONS.get(code, "REJECTED_INVALID_EVENT")
                )
                if code not in FAILURES:
                    status = (
                        "EVENT_INELIGIBLE"
                        if outcome.startswith("INELIGIBLE")
                        else "MEMORY_PROCESSING_FAILED"
                        if outcome == "PROCESSING_FAILED"
                        else "EVENT_REJECTED"
                    )
                result = dict(
                    decision,
                    decision=outcome,
                    reason=code,
                    storage="FAILED"
                    if decision["storage"] == "PENDING"
                    else "NOT_WRITTEN",
                )
                if decision["storage"] == "PENDING":
                    self._count("transaction_failures")
                if status == "EVENT_REJECTED":
                    self._count("rejected")
                if code.startswith("EMS_"):
                    self._count(code)
        elapsed = (perf_counter_ns() - start) / 1e6
        with self._lock:
            self._counts["elapsed_us"] += round(elapsed * 1000)
        if isinstance(result, dict):
            key = (
                result.get("memory_id")
                or result.get("episode_id")
                or result.get("source_event_id")
                or key
            )
        if type(key) is not str or not re.fullmatch("[a-f0-9]{32}", key):
            key = None
        logging.getLogger("eon_ems.memory").info(
            "EMS operation",
            extra={
                "operation": op,
                "trace_id": trace,
                "status": status,
                "error_code": code,
                "elapsed_ms": elapsed,
            },
        )
        return dict(
            status=status,
            id=key,
            result=result,
            error=code,
            timestamp=utc(self.clock()),
            trace_id=trace,
            latency_ms=elapsed,
        )

    def _process(self, a: Access, d: Delivery, save: bool) -> Data:
        decision: Data = dict(
            source_engine="ERS",
            source_event_id=None,
            source_engine_version=None,
            validation="NOT_VALIDATED",
            policy_version=self.policy.eligibility_version,
            processed_at=utc(self.clock()),
            candidate_id=None,
            storage="NOT_WRITTEN",
        )

        def run() -> Data:
            require(type(a) is Access, "EMS_PERMISSION_DENIED")
            a.check("write")
            require(type(d) is Delivery)
            if type(d.ers_version) is str and re.fullmatch(
                "[A-Za-z0-9_.+-]{1,64}", d.ers_version
            ):
                decision["source_engine_version"] = d.ers_version
            raw = b""

            def read() -> bytes:
                nonlocal raw
                raw = d.response() if callable(d.response) else d.response
                return raw

            try:
                item = Intake(self.store, self.clock)._prepare(
                    a, replace(d, response=read)
                )
            except StorageError as exc:
                if type(raw) is bytes and 0 < len(raw) <= 4194304:
                    try:
                        source = identifier(strict_json(raw).get("id", ""))
                    except (
                        ValueError,
                        EMSException,
                        StorageError,
                        RecursionError,
                        OverflowError,
                    ):
                        source = None
                    decision["source_event_id"] = source
                if REASONS.get(exc.code, "").startswith("INELIGIBLE"):
                    self._count(REASONS[exc.code].removeprefix("INELIGIBLE_").lower())
                raise
            e = item.event
            decision.update(
                source_event_id=e["correlation_id"],
                source_engine_version=e["provenance"]["source_version"],
                processed_at=e["temporal"]["processed_at"],
            )
            quality = quality_metrics(strict_json(raw))
            outcome = eligibility(a, item, self.policy)
            self._count("validated", e["disposition"].lower())
            if outcome == "INELIGIBLE_CONFLICT":
                self._count("conflicts")
            positive = outcome.startswith("ELIGIBLE")
            decision.update(
                validation="VALIDATED",
                decision=outcome,
                reason=e["disposition"] if positive else outcome,
                candidate_id=item.memory_id if positive and save else None,
            )
            if not save or (not positive and a.diagnostics is not True):
                return decision
            decision["storage"] = "PENDING"
            return self.repo.form(
                a,
                item if positive else replace(item, memory_id=None),
                decision,
                self.policy,
                quality,
            )

        return self._run("received" if save else "evaluations", run, decision=decision)

    def process_event(self, a: Access, d: Delivery) -> Data:
        return self._process(a, d, True)

    create_memory = process_event

    def evaluate_eligibility(self, a: Access, d: Delivery) -> Data:
        return self._process(a, d, False)

    def get_memory(self, a: Access, mid: str) -> Data:
        return self._run("retrievals", lambda: self.repo.read(a, mid), mid)

    def list_memories(self, a: Access, **filters: Any) -> Data:
        def query() -> Data:
            require(set(filters) <= FILTERS)
            return self.repo.query(a, **filters)

        return self._run("retrievals", query)

    def get_memory_by_source_event(self, a: Access, source: str) -> Data:
        def read() -> Data:
            rows = self.repo.query(a, source_event_id=identifier(source))["memories"]
            require(rows, "NOT_FOUND")
            data: Data = rows[0]
            return data

        return self._run("retrievals", read)

    def get_memories_by_session(self, a: Access, session_id: str, **page: Any) -> Data:
        return self.list_memories(a, session_id=session_id, **page)

    def get_memories_by_interaction(
        self, a: Access, interaction_id: str, **page: Any
    ) -> Data:
        return self.list_memories(a, interaction_id=interaction_id, **page)

    def get_memories_by_episode(self, a: Access, episode_id: str, **page: Any) -> Data:
        return self.list_memories(a, episode_id=episode_id, **page)

    def get_memories_by_category(self, a: Access, category: str, **page: Any) -> Data:
        return self.list_memories(a, category=category, **page)

    def get_memories_by_modality(self, a: Access, modality: str, **page: Any) -> Data:
        return self.list_memories(a, modality=modality, **page)

    def get_memories_by_time_range(
        self, a: Access, start: str, end: str, **page: Any
    ) -> Data:
        return self.list_memories(a, start=start, end=end, **page)

    def get_memory_history(
        self, a: Access, mid: str, after: int = 0, limit: int = 25
    ) -> Data:
        return self._run(
            "retrievals", lambda: self.repo.read(a, mid, "history", after, limit), mid
        )

    def get_memory_associations(
        self, a: Access, mid: str, after: int = 0, limit: int = 25
    ) -> Data:
        return self._run(
            "retrievals",
            lambda: self.repo.read(a, mid, "associations", after, limit),
            mid,
        )

    def get_context(self, a: Access, mid: str) -> Data:
        return self._run("retrievals", lambda: self.repo.read(a, mid, "context"), mid)

    def update_memory(self, a: Access, mid: str, expected: int, **change: Any) -> Data:
        def update() -> Data:
            require(type(a) is Access, "EMS_PERMISSION_DENIED")
            a.check("read")
            return self.repo.revise(a, mid, expected, change)

        return self._run("update", update, mid)

    def associate_context(
        self, a: Access, mid: str, expected: int, level: str, tag: str
    ) -> Data:
        return self.update_memory(
            a, mid, expected, context_tag=tag, context_level=level
        )

    def create_episode(self, a: Access, ids: list[str], tag: str) -> Data:
        return self.update_episode(a, None, 0, ids, tag)

    def update_episode(
        self,
        a: Access,
        episode_id: str | None,
        expected: int,
        ids: list[str],
        tag: str | None = None,
    ) -> Data:
        def change() -> Data:
            require(type(a) is Access, "EMS_PERMISSION_DENIED")
            a.check("read")
            return self.repo.edit_group(a, ids, tag, episode_id, expected)

        return self._run("episodes", change, episode_id)

    def get_episode(self, a: Access, episode_id: str) -> Data:
        return self._run(
            "retrievals", lambda: self.repo.group(a, episode_id), episode_id
        )

    def metrics(self) -> Data:
        with self._lock:
            result: Data = {
                k: self._counts[k]
                for k in (
                    "received",
                    "validated",
                    "eligible",
                    "uncertain",
                    "abstained",
                    "insufficient_evidence",
                    "model_unavailable",
                    "modality_unavailable",
                    "rejected",
                    "duplicates",
                    "created",
                    "updated",
                    "retrievals",
                    "storage_failures",
                    "transaction_failures",
                    "elapsed_us",
                    "operations",
                )
            }
            result.update(self._counts)
            return result

    def get_decision(self, a: Access, event_id: str) -> Data:
        return self._run(
            "retrievals", lambda: self.repo.decision(a, event_id), event_id
        )

    def health(self) -> Data:
        def check() -> Data:
            state = self.store.health()
            require(state == "AVAILABLE", state)
            return dict(
                storage=state,
                channels=self.policy.enabled,
                allow_uncertain=self.policy.allow_uncertain,
                schema="1.0.0",
                features=[
                    "formation",
                    "episodes",
                    "context",
                    "priority",
                    "history",
                    "associations",
                    "archive",
                    "queries",
                ],
            )

        return self._run("health", check)

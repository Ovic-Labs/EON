"""Host-bound advanced EMS operations. No grants, SQL or paths on the wire."""

from collections import Counter
from collections.abc import Callable
from functools import partial
from inspect import signature
from sqlite3 import OperationalError
from threading import Lock
from time import perf_counter
from typing import Any

from ..memory import MemoryEngine
from ..storage import Access, StorageError
from ..storage.database import DB
from ..storage.ports import require
from ..storage.vault import canonical
from ..validation import EMSException, strict_json
from . import patterns, relations, retrieval
from .rules import DECAY_VERSION, Config, Data
from .snapshot import Snapshot

API: dict[str, Callable[..., Data]] = {
    "compare_memory_timestamps": retrieval.compare_memory_timestamps,
    "get_temporal_relationship": retrieval.get_temporal_relationship,
    "reconstruct_event_sequence": retrieval.reconstruct_event_sequence,
    "get_memories_by_time_window": retrieval.get_memories_by_time_window,
    "analyze_temporal_patterns": patterns.analyze_temporal_patterns,
    "compare_memory_context": relations.compare_memory_context,
    "get_contextual_associations": relations.get_contextual_associations,
    "calculate_context_relevance": relations.calculate_context_relevance,
    "reconstruct_context": retrieval.reconstruct_context,
    "find_association_candidates": relations.find_association_candidates,
    "create_memory_association": relations.create_memory_association,
    "get_memory_associations": relations.get_memory_associations,
    "update_association_status": relations.update_association_status,
    "detect_observation_patterns": patterns.detect_observation_patterns,
    "get_detected_patterns": patterns.get_detected_patterns,
    "get_pattern_evidence": patterns.get_pattern_evidence,
    "recalculate_pattern": patterns.recalculate_pattern,
    "rank_relevant_memories": retrieval.rank_relevant_memories,
    "explain_memory_ranking": retrieval.explain_memory_ranking,
    "detect_memory_conflicts": relations.detect_memory_conflicts,
    "get_memory_conflicts": relations.get_memory_conflicts,
    "resolve_memory_conflict": relations.resolve_memory_conflict,
    "calculate_memory_relevance": retrieval.calculate_memory_relevance,
    "evaluate_memory_decay": retrieval.evaluate_memory_decay,
    "find_consolidation_candidates": relations.find_consolidation_candidates,
    "get_consolidation_history": relations.get_consolidation_history,
    "history": relations.history,
}

DEFAULT = Config()


class Intelligence:
    def __init__(
        self,
        core: MemoryEngine,
        access: Access | tuple[Access, ...],
        config: Config = DEFAULT,
    ):
        require(type(config) is Config)
        self._core = core
        self._cfg = config
        require(type(access) in (Access, tuple), "EMS_PERMISSION_DENIED")
        self._grants = (access,) if isinstance(access, Access) else access
        self._counts: Counter[str] = Counter(
            dict.fromkeys(
                (
                    "temporal_queries",
                    "temporal_ordering_failures",
                    "context_comparisons",
                    "reconstructions",
                    "associations_created",
                    "associations_rejected",
                    "pattern_candidates",
                    "qualified_patterns",
                    "pattern_recalculations",
                    "ranking_requests",
                    "conflict_detections",
                    "unresolved_conflicts",
                    "decay_calculations",
                    "consolidation_candidates",
                    "consolidation_operations",
                    "database_errors",
                    "authorization_failures",
                    "elapsed_us",
                    "sql_statements",
                ),
                0,
            )
        )
        self._lock = Lock()

    def __getattr__(self, name: str) -> Callable[..., Data]:
        if name not in API:
            raise AttributeError(name)
        return partial(self.call, name)

    def metrics(self) -> Data:
        with self._lock:
            return dict(self._counts)

    def call(self, operation: str, /, *args: Any, **kwargs: Any) -> Data:
        queries = 0
        start = perf_counter()
        snapshot = None

        def trace(_: str) -> None:
            nonlocal queries
            queries += 1

        def transaction(c: DB, t: str) -> Data:
            nonlocal snapshot
            s = Snapshot(self._core, self._grants, self._cfg, c, t)
            snapshot = s
            c.set_trace_callback(trace)
            c.set_progress_handler(lambda: int(perf_counter() >= s.deadline), 1000)
            try:
                result = API[operation](s, *args, **kwargs)
                s.check()
                action = "EMS4_" + operation.upper()
                if s.counters.get("decay_calculations"):
                    action += "_" + DECAY_VERSION
                for scope in s.scopes:
                    s.db._log(c, t, scope, action)
                return result
            except OperationalError as exc:
                if perf_counter() >= s.deadline:
                    raise StorageError("QUERY_TIMEOUT") from exc
                raise
            finally:
                c.set_progress_handler(None, 0)
                c.set_trace_callback(None)

        def run() -> Data:
            require(type(operation) is str and operation in API)
            require(1 <= len(self._grants) <= 16, "EMS_PERMISSION_DENIED")
            for a in self._grants:
                require(type(a) is Access, "EMS_PERMISSION_DENIED")
                a.check("read")
            try:
                require(len(canonical([args, kwargs])) <= 32768, "REQUEST_TOO_LARGE")
                signature(API[operation]).bind(None, *args, **kwargs)
            except (ValueError, TypeError, RecursionError):
                raise StorageError("INVALID_REQUEST") from None
            return self._core.store._run(transaction)

        response = self._core._run("intelligence", run)
        elapsed = round((perf_counter() - start) * 1e6)
        with self._lock:
            self._counts.update(
                operations=1, elapsed_us=elapsed, sql_statements=queries
            )
            if snapshot is not None and not response["error"]:
                self._counts.update(snapshot.counters)
            error = response["error"]
            if error:
                self._counts["failures"] += 1
                if error == "EMS_PERMISSION_DENIED":
                    self._counts["authorization_failures"] += 1
                elif error == "INVALID_TIME":
                    self._counts["temporal_ordering_failures"] += 1
                elif error in (
                    "STORAGE_UNAVAILABLE",
                    "STORAGE_BUSY",
                    "INTEGRITY_ERROR",
                    "QUERY_TIMEOUT",
                ):
                    self._counts["database_errors"] += 1
        return response

    def handle(self, request: bytes) -> bytes:
        try:
            require(type(request) is bytes and 0 < len(request) <= 32768)
            d = strict_json(request)
            require(
                set(d) == {"version", "op", "params"}
                and d["version"] == "intelligence-1"
                and type(d["op"]) is str
                and type(d["params"]) is dict
            )
        except (
            StorageError,
            ValueError,
            TypeError,
            EMSException,
            RecursionError,
            OverflowError,
        ):
            return canonical(dict(version="intelligence-1", **self.call("")))
        return canonical(
            dict(version="intelligence-1", **self.call(d["op"], **d["params"]))
        )

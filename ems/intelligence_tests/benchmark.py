"""On-disk engineering baseline. Synthetic IDs, timestamps and fixture variations."""

import json
import os
import platform
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter, process_time

import psutil
from eon_ems.intelligence import Intelligence
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import SQLiteStore

from .helpers import OPT, A, add, category


def main():
    report = dict(
        platform=platform.platform(),
        processor=platform.processor(),
        logical=os.cpu_count(),
        ram_bytes=psutil.virtual_memory().total,
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        records=96,
    )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "bench"
        db = SQLiteStore(
            path,
            os.urandom(32),
            create=True,
            clock=lambda: datetime(2020, 1, 3, tzinfo=UTC),
            ttl=3600,
            timeout_ms=2000,
        )
        core = MemoryEngine(db, Policy(True))
        ids = [add(core, n * 10) for n in range(96)]
        cat = category(core, ids[0])
        intel = Intelligence(core, A, OPT)

        def measure(name, fn, workers=1, n=20):
            def sample(k):
                start = perf_counter()
                response = fn(k)
                return (perf_counter() - start) * 1000, response["error"]

            q = intel.metrics().get("sql_statements", 0)
            start = perf_counter()
            cpu = process_time()
            if workers == 1:
                samples = [sample(k) for k in range(n)]
            else:
                with ThreadPoolExecutor(workers) as pool:
                    samples = list(pool.map(sample, range(n)))
            duration = perf_counter() - start
            used = process_time() - cpu
            values = sorted(x[0] for x in samples)
            failures = [x[1] for x in samples if x[1]]
            report[name] = dict(
                operations=n,
                concurrency=workers,
                errors=len(failures),
                cpu_seconds=round(used, 4),
                cpu_percent_one_core=round(used / duration * 100, 2),
                ops_per_sec=round(n / duration, 2),
                median_ms=round(median(values), 3),
                p95_ms=round(values[ceil(0.95 * n) - 1], 3),
                sql_statements=intel.metrics()["sql_statements"] - q,
            )
            if failures:
                raise RuntimeError(failures)

        measure(
            "temporal",
            lambda k: intel.get_memories_by_time_window(
                "immediate", "2020-01-02T00:08:00Z"
            ),
        )
        measure(
            "candidate", lambda k: intel.find_association_candidates(ids[k], limit=16)
        )
        measure("pattern", lambda k: intel.detect_observation_patterns("category", cat))
        measure("reconstruction", lambda k: intel.reconstruct_context(limit=25))
        measure("ranking", lambda k: intel.rank_relevant_memories(limit=10))
        measure(
            "grouping", lambda k: intel.find_consolidation_candidates(ids[k : k + 4])
        )
        measure("parallel_reads", lambda k: intel.reconstruct_context(limit=10), 4)
        assert db.health() == "AVAILABLE"
        report.update(
            database_bytes=path.stat().st_size,
            peak_process_bytes=getattr(
                psutil.Process().memory_info(), "peak_wset", None
            ),
            storage=db.usage(),
            telemetry=intel.metrics(),
        )
        db.close()
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

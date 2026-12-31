"""Run from the repository root. Generated identifiers on an engineering fixture."""

import json
import os
import platform
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import psutil
from eon_ems.storage import Intake, SQLiteStore

from .test_storage import A, delivery


def main():
    report = {
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "logical": os.cpu_count(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "ram_bytes": psutil.virtual_memory().total,
    }

    def measure(label, fn, n=20, units=1, workers=1):
        def sample(i):
            start = perf_counter()
            fn(i)
            return (perf_counter() - start) * 1000

        start = perf_counter()
        if workers == 1:
            times = [sample(i) for i in range(n)]
        else:
            with ThreadPoolExecutor(workers) as pool:
                times = list(pool.map(sample, range(n)))
        report[label] = {
            "calls": n,
            "units_per_call": units,
            "median_ms": round(median(times), 3),
            "p95_ms": round(sorted(times)[ceil(0.95 * n) - 1], 3),
            "units_per_sec": round(n * units / (perf_counter() - start), 2),
        }

    key = os.urandom(32)
    with TemporaryDirectory() as temp:
        path = Path(temp) / "perf"
        at = datetime.now(UTC)
        db = SQLiteStore(path, key, ttl=600, create=True, clock=lambda: at)
        report["empty_bytes"] = path.stat().st_size
        engine = Intake(db, lambda: at)
        items = [delivery() for _ in range(1060)]
        measure("single", lambda i: engine.ingest(A, items[i]))
        measure(
            "batch", lambda i: engine.batch(A, items[20 + i * 25 : 45 + i * 25]), 40, 25
        )
        measure(
            "concurrent4", lambda i: engine.ingest(A, items[1020 + i]), 40, workers=4
        )
        report["filled_bytes"] = path.stat().st_size
        ids = [e["event_id"] for e in db.list_events(A, limit=50)["events"]]
        measure("duplicate", lambda i: engine.ingest(A, items[i]))
        measure("get", lambda i: db.get_event(A, ids[i]))
        measure("session_page25", lambda i: db.list_events(A))
        measure(
            "time_page25",
            lambda i: db.list_events(
                A, start="2020-01-01T00:00:00Z", end="2020-01-03T00:00:00Z"
            ),
        )

        def reopen(i):
            other = SQLiteStore(path, key, ttl=600)
            assert other.verify(A, ids[i])
            other.close()

        measure("reopen_verify", reopen)
        measure(
            "delete", lambda i: db.execute_deletion(A, db.request_deletion(A, ids[i]))
        )
        at += timedelta(seconds=601)
        measure("expire", lambda i: db.maintain(), 1, 1040)
        assert not db.list_events(A)["events"]
        report["main_connections"] = db.usage()
        report["peak_process_bytes"] = getattr(
            psutil.Process().memory_info(), "peak_wset", None
        )
        db.close()
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

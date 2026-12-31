"""Single-workstation engineering baseline using synthetic source IDs."""

import json
import os
import platform
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import psutil
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import SQLiteStore

from ems.storage_tests.test_storage import A, delivery


def main():
    report = dict(
        system=platform.platform(),
        processor=platform.processor(),
        logical=os.cpu_count(),
        ram=psutil.virtual_memory().total,
        python=platform.python_version(),
        database=sqlite3.sqlite_version,
        ttl=3600,
        timeout_ms=500,
    )

    def profile(name, count, fn, expected="OK", threads=1):
        def one(i):
            t = perf_counter()
            reply = fn(i)
            return (perf_counter() - t) * 1000, reply["status"], reply["id"]

        start = perf_counter()
        if threads > 1:
            with ThreadPoolExecutor(threads) as pool:
                runs = list(pool.map(one, range(count)))
        else:
            runs = [one(i) for i in range(count)]
        elapsed = perf_counter() - start
        times = sorted(x[0] for x in runs)
        errors = sum(x[1] != expected for x in runs)
        report[name] = dict(
            n=count,
            threads=threads,
            errors=errors,
            error_rate=errors / count,
            ops_s=round(count / elapsed, 2),
            median_ms=round(median(times), 3),
            p95_ms=round(times[ceil(0.95 * count) - 1], 3),
        )
        if errors:
            raise RuntimeError((name, report[name]))
        return [x[2] for x in runs]

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "bench"
        db = SQLiteStore(path, os.urandom(32), create=True, ttl=3600)
        engine = MemoryEngine(db, Policy(True))
        items = [delivery() for _ in range(240)]
        profile(
            "admission",
            40,
            lambda i: engine.evaluate_eligibility(A, items[i]),
            "ELIGIBLE_WITH_UNCERTAINTY",
        )
        ids = profile(
            "formation",
            160,
            lambda i: engine.process_event(A, items[i]),
            "MEMORY_CREATED_WITH_UNCERTAINTY",
        )
        profile(
            "concurrent",
            80,
            lambda i: engine.process_event(A, items[i + 160]),
            "MEMORY_CREATED_WITH_UNCERTAINTY",
            4,
        )
        profile(
            "duplicate",
            30,
            lambda i: engine.process_event(A, items[i]),
            "MEMORY_ALREADY_EXISTS",
        )
        profile(
            "episode_pair",
            30,
            lambda i: engine.create_episode(A, ids[2 * i : 2 * i + 2], "session"),
        )
        profile(
            "context",
            30,
            lambda i: engine.associate_context(A, ids[i], 1, "INTERACTION", "phase"),
        )
        profile("get", 40, lambda i: engine.get_memory(A, ids[i]))
        profile(
            "query_25",
            30,
            lambda i: engine.list_memories(A, modality="vision", limit=25),
        )
        assert db.health() == "AVAILABLE"
        report.update(
            bytes=path.stat().st_size,
            usage=db.usage(),
            metrics=engine.metrics(),
            peak_bytes=getattr(psutil.Process().memory_info(), "peak_wset", None),
        )
        db.close()
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

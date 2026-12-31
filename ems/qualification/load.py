"""Repeatable loopback contention and soak measurements. No live recognition."""

import argparse
import json
import math
import os
import platform
import sqlite3
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Thread

import psutil
from eon_ems.public import APIError

from ems.api_tests.helpers import host
from ems.api_tests.test_api import send
from ems.storage_tests.test_storage import delivery


def run(seconds, records):
    proc = psutil.Process()
    report = dict(
        os=platform.platform(),
        cpu=platform.processor(),
        logical=os.cpu_count(),
        ram_bytes=psutil.virtual_memory().total,
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        seconds=seconds,
        records=records,
        profiles=[],
    )
    with host(rpm=60000, ttl=3600) as (c, clients, s, _):
        store = s.service.core.store
        initial = store._path.stat().st_size
        start = time.perf_counter()
        fixtures = [delivery() for _ in range(records)]
        ids = [send(clients["ERS"], d)["data"]["memory_id"] for d in fixtures]
        assert len(set(ids)) == records
        report.update(
            seed_seconds=round(time.perf_counter() - start, 3),
            seed_growth_bytes=store._path.stat().st_size - initial,
        )
        assert len(list(c.memories(limit=32))) == records

        def profile(workers, duration, read_only):
            stop = Event()
            samples = []

            def monitor():
                while not stop.wait(0.25):
                    samples.append(
                        (
                            proc.memory_info().rss,
                            proc.num_threads(),
                            proc.num_handles()
                            if hasattr(proc, "num_handles")
                            else proc.num_fds(),
                        )
                    )

            watcher = Thread(target=monitor)
            watcher.start()

            def task(k):
                lat = []
                counts = Counter()
                n = k
                while time.perf_counter() < deadline:
                    before = time.perf_counter()
                    i = n % records
                    try:
                        if read_only or n % 10 < 6:
                            assert c.get_memory(ids[i])["memory_id"] == ids[i]
                            counts["get"] += 1
                        elif n % 10 == 6:
                            assert (
                                len(c.call("list_memories", limit=8)["memories"]) == 8
                            )
                            counts["page"] += 1
                        elif n % 10 == 7:
                            assert c.call("reconstruct_context", limit=8)["records"]
                            counts["timeline"] += 1
                        elif n % 10 == 8:
                            assert (
                                send(clients["ERS"], fixtures[i])["data"]["memory_id"]
                                == ids[i]
                            )
                            counts["duplicate"] += 1
                        else:
                            assert (
                                send(clients["ERS"])["data"]["status"]
                                == "MEMORY_CREATED_WITH_UNCERTAINTY"
                            )
                            counts["insert"] += 1
                    except APIError as exc:
                        counts[exc.code] += 1
                    lat.append((time.perf_counter() - before) * 1000)
                    n += 1
                return lat, counts

            start = time.perf_counter()
            deadline = start + duration
            cpu = time.process_time()
            try:
                with ThreadPoolExecutor(workers) as pool:
                    batches = list(pool.map(task, range(workers)))
            finally:
                stop.set()
                watcher.join()
            wall = time.perf_counter() - start
            lat = sorted(t for x, _ in batches for t in x)
            counts = sum((v for _, v in batches), Counter())
            errors = sum(v for k, v in counts.items() if k.startswith("EMS_"))
            report["profiles"].append(
                dict(
                    workers=workers,
                    read_only=read_only,
                    wall_s=round(wall, 3),
                    calls=len(lat),
                    errors=errors,
                    error_rate=round(errors / len(lat), 6),
                    counts=counts,
                    throughput=round((len(lat) - errors) / wall, 2),
                    p50_ms=round(statistics.median(lat), 3),
                    p95_ms=round(lat[math.ceil(0.95 * len(lat)) - 1], 3),
                    p99_ms=round(lat[math.ceil(0.99 * len(lat)) - 1], 3),
                    max_ms=round(max(lat), 3),
                    cpu_pct_one_core=round((time.process_time() - cpu) * 100 / wall, 2),
                    peak_rss=max(x[0] for x in samples),
                    peak_threads=max(x[1] for x in samples),
                    peak_handles=max(x[2] for x in samples),
                    start_rss=samples[0][0],
                    end_rss=samples[-1][0],
                )
            )

        for n in (1, 4, 12):
            profile(n, 4, True)
        profile(8, seconds, False)
        observed = {r["memory_id"] for r in c.memories(limit=32)}
        inserted = report["profiles"][-1]["counts"].get("insert", 0)
        assert len(observed) == records + inserted and set(ids) <= observed
        assert c.health()["storage"] == "AVAILABLE"
        report.update(
            verified_records=len(observed),
            db_bytes=store._path.stat().st_size,
            store=store.usage(),
            peak_http=s.peak,
        )
    print(json.dumps(report, indent=2))
    if any(row["errors"] for row in report["profiles"]):
        raise SystemExit(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=int, choices=range(3, 301), default=60)
    p.add_argument("--records", type=int, choices=range(32, 2049), default=512)
    args = p.parse_args()
    run(args.seconds, args.records)

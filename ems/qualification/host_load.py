"""Exercise the real TLS launcher with background maintenance in a separate process."""

import json
import math
import os
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread

import psutil
from eon_ems.public import APIError, EMSClient

from ems.api_tests.test_api import send
from ems.api_tests.test_boundary import issue_certificate
from ems.storage_tests.test_storage import delivery
from ems.tests.test_ems import CTX


def exercise(tmp, seconds):
    chain, private = issue_certificate(tmp)
    token = tmp / "bearer"
    token.write_text(secrets.token_urlsafe(32))
    cfg = tmp / "config.json"
    principal = dict(
        identity="benchmark",
        role="OPERATOR",
        session=CTX["session_id"],
        interaction=CTX["interaction_id"],
        consent=True,
        review=True,
        diagnostics=True,
        expires=int(time.time()) + 600,
        token_file=str(token),
    )
    cfg.write_text(
        json.dumps(
            dict(
                version="1",
                port=0,
                ttl=900,
                cert=str(chain),
                key_file=str(private),
                principals=[principal],
                database=str(tmp / "local"),
                create=True,
                allow_uncertain=True,
                rpm=60000,
            )
        )
    )
    args = [sys.executable, "-m", "eon_ems.public.cli", "serve", str(cfg)]
    with subprocess.Popen(
        args,
        env=dict(os.environ, EMS_STORAGE_KEY=secrets.token_hex(32)),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as proc:
        try:
            lines = []
            th = Thread(target=lambda: lines.append(proc.stdout.readline()))
            th.start()
            th.join(20)
            assert lines and lines[0].startswith("EMS https://127.0.0.1:")
            c = EMSClient(
                lines[0].split()[1].split("/api/")[0],
                token.read_text(),
                ca_file=str(chain),
            )
            assert c.call("health/ready")["storage"] == "AVAILABLE"
            fixtures = [delivery() for _ in range(96)]
            ids = [send(c, d)["data"]["memory_id"] for d in fixtures]
            assert len(set(ids)) == len(ids)

            def worker(k):
                times = []
                counts = Counter()
                while time.perf_counter() < until:
                    i = k % len(ids)
                    before = time.perf_counter()
                    try:
                        if k % 10 == 0:
                            assert (
                                send(c)["data"]["status"]
                                == "MEMORY_CREATED_WITH_UNCERTAINTY"
                            )
                            counts["insert"] += 1
                        elif k % 10 == 1:
                            assert send(c, fixtures[i])["data"]["memory_id"] == ids[i]
                            counts["duplicate"] += 1
                        elif k % 10 == 2:
                            assert (
                                len(c.call("list_memories", limit=8)["memories"]) == 8
                            )
                            counts["page"] += 1
                        else:
                            assert c.get_memory(ids[i])["memory_id"] == ids[i]
                            counts["read"] += 1
                    except APIError as exc:
                        counts[exc.code] += 1
                    times.append((time.perf_counter() - before) * 1000)
                    k += 1
                return times, counts

            process = psutil.Process(proc.pid)
            cpu = process.cpu_times()
            start = time.perf_counter()
            until = start + seconds
            rss = []
            with ThreadPoolExecutor(8) as pool:
                futures = [pool.submit(worker, k) for k in range(8)]
                while not all(f.done() for f in futures):
                    rss.append(process.memory_info().rss)
                    time.sleep(0.2)
                batches = [f.result() for f in futures]
            elapsed = time.perf_counter() - start
            end = process.cpu_times()
            diagnostics = c.call("diagnostics")
            lat = sorted(t for batch, _ in batches for t in batch)
            counts = sum((x for _, x in batches), Counter())
            errors = len(lat) - sum(
                counts[k] for k in ("read", "page", "insert", "duplicate")
            )
            observed = {row["memory_id"] for row in c.memories(limit=32)}
            assert len(observed) == len(ids) + counts["insert"] and set(ids) <= observed
            runtime = diagnostics["runtime"]
            print(
                json.dumps(
                    dict(
                        workers=8,
                        seconds=round(elapsed, 3),
                        calls=len(lat),
                        errors=errors,
                        counts=counts,
                        throughput=round((len(lat) - errors) / elapsed, 2),
                        p50_ms=round(statistics.median(lat), 3),
                        p95_ms=round(lat[math.ceil(0.95 * len(lat)) - 1], 3),
                        p99_ms=round(lat[math.ceil(0.99 * len(lat)) - 1], 3),
                        max_ms=round(max(lat), 3),
                        peak_server_rss=max(rss),
                        server_cpu_pct_one_core=round(
                            (end.user + end.system - cpu.user - cpu.system)
                            * 100
                            / elapsed,
                            2,
                        ),
                        verified_records=len(observed),
                        runtime=runtime,
                        store=diagnostics["storage_usage"],
                    ),
                    indent=2,
                )
            )
            assert runtime["counters"]["maintenance_ok"] > 1 and not runtime[
                "counters"
            ].get("maintenance_failed")
            assert not errors
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp), 120)

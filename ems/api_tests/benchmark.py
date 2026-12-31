"""CPU loopback baseline with synthetic engineering fixtures, no model calls."""

import json
import math
import os
import platform
import sqlite3
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import psutil
from eon_ems.public import APIError, EMSClient, ERSConnector
from eon_ems.public.contract import response_validator, valid
from eon_ems.validation import strict_json

from ems.storage_tests.test_storage import delivery

from .helpers import host


def main():
    with host() as (c, clients, server, url):
        source = ERSConnector(clients["ERS"])
        deliveries = [delivery() for _ in range(32)]
        report = dict(
            python=platform.python_version(),
            os=platform.platform(),
            cpu=platform.processor(),
            logical=os.cpu_count(),
            ram=psutil.virtual_memory().total,
            sqlite=sqlite3.sqlite_version,
            records=len(deliveries),
            profiles={},
        )

        def measure(name, fn, n=20, workers=1):
            def one(i):
                started = time.perf_counter()
                try:
                    reply = fn(i)
                    ms = (time.perf_counter() - started) * 1000
                    return ms, reply["elapsed_ms"], ms - reply["elapsed_ms"]
                except APIError:
                    return None

            start = time.perf_counter()
            cpu = time.process_time()
            if workers == 1:
                samples = [one(i) for i in range(n)]
            else:
                with ThreadPoolExecutor(workers) as pool:
                    samples = list(pool.map(one, range(n)))
            wall = time.perf_counter() - start
            elapsed = time.process_time() - cpu
            good = [v for v in samples if v]

            def stats(values):
                return [
                    round(statistics.median(values), 3),
                    round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 3),
                ]

            report["profiles"][name] = dict(
                n=n,
                workers=workers,
                error_rate=(n - len(good)) / n,
                rps=round(len(good) / wall, 2),
                cpu_sec=round(elapsed, 4),
                cpu_core_pct=round(100 * elapsed / wall, 2),
                **{
                    label: stats([v[j] for v in good])
                    for j, label in enumerate(
                        ["end_to_end_ms", "handler_ms", "outside_handler_ms"]
                    )
                },
            )
            assert len(good) == n

        def create(i):
            d = deliveries[i]
            r = source.ingest(d.response, d.context, d.ers_version)
            assert r["data"]["memory_id"]
            return r

        measure("ingest_create", create, 32)
        keys = [m["memory_id"] for m in c.memories()]
        assert len(keys) == 32
        measure("health", lambda i: c.request("health"))
        measure("get", lambda i: c.request("get_memory", memory_id=keys[i]))
        measure("page8", lambda i: c.request("list_memories", limit=8))
        measure(
            "parallel_get",
            lambda i: c.request("get_memory", memory_id=keys[i % 32]),
            40,
            4,
        )
        cursor = c.call("events", limit=1)["next_cursor"]

        def resume(i):
            with EMSClient(url, c._token) as fresh:
                r = fresh.request("events", limit=1, cursor=cursor)
                assert len(r["data"]["items"]) == 1
                return r

        measure("resume", resume)
        # Isolate client JSON processing from network and handler time. Replay
        # only an actual response from this run, never return it as a service.
        params = {"memory_id": keys[0]}
        raw = json.dumps(
            c.request("get_memory", **params), separators=(",", ":")
        ).encode()
        timings = []
        for _ in range(40):
            start = time.perf_counter()
            assert valid("get_memory", params)
            json.dumps(params, allow_nan=False, separators=(",", ":")).encode()
            payload = strict_json(raw)
            assert valid("reply", payload)
            assert response_validator("get_memory").is_valid(payload["data"])
            timings.append((time.perf_counter() - start) * 1000)
        report["python_sdk_codec_ms"] = [
            round(statistics.median(timings), 3),
            round(sorted(timings)[37], 3),
        ]
        report.update(
            peak_http=server.peak,
            storage=server.service.core.store.usage(),
            peak_working_set=getattr(psutil.Process().memory_info(), "peak_wset", None),
        )
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

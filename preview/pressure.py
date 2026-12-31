"""Local diagnostic for a first request and concurrent submissions."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import perf_counter

import psutil

from preview.engine import Engine, Problem


def main():
    data = {"vision": Path("build/case-portrait.jpg").read_bytes()}
    start = perf_counter()
    engine = Engine(models_dir="build/ers-models")
    try:
        init = perf_counter()
        first = engine.run("first", data)
        wall_ms = (perf_counter() - start) * 1000
        barrier = Barrier(4, timeout=5)

        def run(i):
            barrier.wait()
            try:
                return engine.run(str(i), data)["estimate"]["status"]
            except Problem as e:
                return e.code

        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(run, range(4)))
        print(
            json.dumps(
                dict(
                    config=engine.fingerprint,
                    init_ms=(init - start) * 1000,
                    first_request_ms=first["backend_ms"],
                    start_and_run_ms=wall_ms,
                    submitted=len(outcomes),
                    outcomes=outcomes,
                    rss_bytes=psutil.Process().memory_info().rss,
                    counts=engine.health()["counts"],
                ),
                indent=2,
            )
        )
    finally:
        engine.close()


if __name__ == "__main__":
    main()

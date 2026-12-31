"""Measure wrapper operations separately on the same generated feature grid."""

import asyncio
import json
import os
import platform
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil
from eon_ers import ERS
from eon_ers.batch import Job
from eon_ers.catalog import FIXTURES
from eon_ers.engine.registry import load_model
from eon_ers.multimodal import Options, Sample


def stats(values):
    return {
        "count": len(values),
        "mean_us": float(np.mean(values)),
        "p95_us": float(np.percentile(values, 95)),
    }


def timed(fn, n):
    fn()
    values = []
    for _ in range(n):
        t = perf_counter()
        fn()
        values.append((perf_counter() - t) * 1e6)
    return stats(values)


async def main():
    proc = psutil.Process()
    data = {
        "python": platform.python_version(),
        "system": platform.platform(),
        "threads": os.getenv("OPENBLAS_NUM_THREADS"),
    }

    def initialize():
        with ERS() as e:
            assert e.state == "READY"

    data["open_close"] = timed(initialize, 500)
    with ERS(model_directory="tests/models/registry", log_level="ERROR") as sdk:
        ref = FIXTURES[0]
        path = sdk.catalog.artifact(ref)
        data["pinned_load"] = timed(
            lambda: load_model(path, ref.pin, experimental=True), 20
        )
        data["activate"] = timed(
            lambda: sdk.activate(ref.model_id, experimental=True), 20
        )
        net = sdk._network("vision")
        x = net.centers[:1].copy()

        def core():
            return net.predict(x, [1.0], [0])[0]

        def api():
            return sdk.analyze_batch("vision", x, [1.0], [0])[0]

        assert core().as_dict() == api().as_dict()
        for fn in (core, api):
            fn()
        pairs = []
        for i in range(500):
            values = {}
            for fn in (core, api) if i % 2 else (api, core):
                t = perf_counter()
                for _ in range(5):
                    fn()
                values[fn.__name__] = (perf_counter() - t) * 200000
            pairs.append(values)
        for key in ("core", "api"):
            data[key] = stats([x[key] for x in pairs])
        data["wrapper_delta_us"] = data["api"]["mean_us"] - data["core"]["mean_us"]
        row = api()
        result = sdk.analyze_multimodal(image=row)
        data["validated_export"] = timed(result.to_json, 100)
        jobs = [Job(f"i{i}", image=Sample(row)) for i in range(64)]

        def batch():
            assert (
                sum(item.status == "COMPLETED" for item in sdk.process_batch(jobs))
                == 64
            )

        data["batch_64"] = timed(batch, 10)
        data["items_per_second"] = 64e6 / data["batch_64"]["mean_us"]
        opts = Options(enabled=("vision",))
        events = [
            Sample(sdk.analyze_batch("vision", x, [1.0], [i])[0]) for i in range(201)
        ]
        data["direct_fusion"] = timed(
            lambda: sdk.analyze_multimodal(image=events[0], options=opts), 200
        )
        samples = []
        async with sdk.create_stream_session(opts) as session:
            await session.submit("vision", events[0])
            for event in events[1:]:
                t = perf_counter()
                item = await session.submit("vision", event)
                samples.append((perf_counter() - t) * 1e6)
                assert item.status == "COMPLETED"
        data["stream"] = stats(samples)
        data["stream_delta_us"] = (
            data["stream"]["mean_us"] - data["direct_fusion"]["mean_us"]
        )
    data["peak_working_set_mib"] = (
        getattr(proc.memory_info(), "peak_wset", 0) / 2**20 or None
    )
    data["end_rss_mib"] = proc.memory_info().rss / 2**20
    Path("build/sdk-benchmark.json").write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data))


if __name__ == "__main__":
    asyncio.run(main())

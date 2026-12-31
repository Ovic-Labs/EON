"""Windows/Linux CPU qualification. Only generated inputs, no media persisted."""

import asyncio
import json
import os
import platform
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter, process_time
from dataclasses import replace

start = perf_counter()
import numpy as np
import psutil
from phase4 import sources, measure
from eon_ers import ERS
from eon_ers.errors import ResourceError
from eon_ers.media import Context, vision, audio
from eon_ers.engine.features import visual, acoustic
from eon_ers.multimodal import Options, Sample
from eon_ers.batch import Job


def launch():
    instance = ERS.load("deployment/profiles/cpu-server.json")
    for k in ("vision", "audio"):
        instance.activate(f"ers-{k}-synthetic", experimental=True)
    return instance


def summary(times):
    return dict(
        n=len(times),
        p50_ms=float(np.median(times)),
        p95_ms=float(np.percentile(times, 95)),
        p99_ms=float(np.percentile(times, 99)) if len(times) >= 100 else None,
        per_second=1000 * len(times) / sum(times),
    )


def bench(fn, n=100):
    times = []
    for _ in range(n):
        t = perf_counter()
        fn()
        times.append((perf_counter() - t) * 1000)
    return summary(times)


async def run(sdk):
    process = psutil.Process()
    cpu = platform.processor()
    if os.name == "nt":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0]
    image, sound, raster = sources()
    out = dict(
        cpu=cpu,
        physical=psutil.cpu_count(False),
        logical=os.cpu_count(),
        ram_gib=psutil.virtual_memory().total / 2**30,
        system=platform.platform(),
        python=platform.python_version(),
        threads=[os.getenv(k) for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")],
        models=sdk.loaded_models(),
        pcm_samples=len(sound.data) // 2,
        synthetic=True,
    )

    def picture():
        return vision.process(image.data, vision.Profile(normalize=False))

    def signal():
        return audio.process(sound.data, pcm=sound.pcm, target_rate=16000, mono=True)

    pic = picture()
    samples = signal().samples[:, 0].astype(float)

    def pipeline():
        r = sdk.analyze_multimodal(
            image=image,
            audio=sound,
            video=Sample(((i * 100000, raster) for i in range(3)), pre_cropped=True),
        )
        assert len(r.fusion["used"]) == 3 and not r.processing["errors"]

    pipeline()
    clock = perf_counter()
    cpu_start = process_time()

    def batch():
        rows = list(sdk.process_batch(Job(str(i), image=image) for i in range(8)))
        assert len(rows) == 8 and all(
            row.error is None and row.result.fusion["used"] for row in rows
        )

    out["stages"] = {
        "initialize": bench(lambda: ERS().close()),
        "warm_profile_and_load": bench(lambda: launch().close(), 20),
        "activate_vision": bench(
            lambda: sdk.activate("ers-vision-synthetic", experimental=True)
        ),
        "image": bench(picture),
        "audio": bench(signal),
        "visual": bench(lambda: visual(pic, 16, Context())),
        "acoustic": bench(lambda: acoustic(samples, 16)),
        "three": bench(pipeline),
        "batch8": bench(
            batch,
            25,
        ),
    }
    out["profiles"] = {}
    for name, n, f in [
        ("stream", 300, 0),
        ("short", 10, 20),
        ("long", 2, 500),
        ("two", 100, 0),
        ("single", 100, 0),
    ]:
        out["profiles"][name] = await measure(sdk, name, n, f)
    rss = []

    def worker(n):
        with launch() as instance:
            for _ in range(n):
                r = instance.analyze_multimodal(image=image, audio=sound)
                assert r.fusion["used"] and not r.processing["errors"]

    t = perf_counter()
    with ThreadPoolExecutor(2) as pool:
        for _ in range(5):
            list(pool.map(worker, [100, 100]))
            rss.append(process.memory_info().rss)
    out["concurrent_rps"] = 1000 / (perf_counter() - t)
    out["rss_bytes_per_200"] = rss
    session = sdk.create_stream_session(Options(capacity=4))
    await session.start()
    rejected = 0
    futures = []
    for i in range(100):
        try:
            futures.append(session.submit("audio", replace(sound, timestamp_us=i)))
        except ResourceError:
            rejected += 1
    depth = session.queue.qsize()
    t = perf_counter()
    await session.stop(cancel=True)
    out["saturation"] = dict(
        depth=depth,
        rejected=rejected,
        cancel_ms=(perf_counter() - t) * 1000,
        cancelled=sum(f.cancelled() for f in futures),
    )
    assert rejected == 96 and all(f.cancelled() for f in futures)
    out["duration_s"] = perf_counter() - clock
    out["cpu_pct"] = 100 * (process_time() - cpu_start) / out["duration_s"]
    out["peak_bytes"] = getattr(process.memory_info(), "peak_wset", None)
    return out


if __name__ == "__main__":
    with launch() as sdk:
        cold = (perf_counter() - start) * 1000
        result = asyncio.run(run(sdk))
        result["cold_import_load_ms"] = cold
        Path(sys.argv[1]).write_text(
            json.dumps(result, indent=2, allow_nan=False) + "\n"
        )

"""Local generated PNG, PCM and timestamped raster benchmark."""

import asyncio
import json
import os
import platform
from dataclasses import asdict, replace
from fractions import Fraction
from pathlib import Path
from statistics import mean
from time import perf_counter, process_time

import av
import numpy as np
import psutil
from eon_ers.media.vision import Raster
from eon_ers.multimodal import LOW_LATENCY, Options, Sample
from evaluate_fusion import loaded
from fixture_corpus import icon, tone


def sources():
    rng = np.random.default_rng(407)
    rgb = np.repeat(icon(0, rng)[:, :, None], 3, axis=2)
    codec = av.CodecContext.create("png", "w")
    codec.width = codec.height = 48
    codec.pix_fmt = "rgb24"
    codec.time_base = Fraction(1, 1)
    png = bytes(codec.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24"))[0])
    audio = Sample(
        (tone(2, rng) * 32767).astype("<i2").tobytes(), pcm=(16000, 1, "s16le")
    )
    return Sample(png, pre_cropped=True), audio, Raster(rgb)


def summary(times):
    return dict(mean_ms=mean(times), p95_ms=float(np.percentile(times, 95)))


async def measure(sdk, profile, count, frames=0):
    image, audio, raster = sources()
    opts = LOW_LATENCY if profile == "stream" else Options()
    proc = psutil.Process()
    rss = proc.memory_info().rss
    session = sdk.create_stream_session(opts)
    if profile == "stream":
        await session.start()
    times, queue, fusion = [], [], []
    parts = {}
    start = perf_counter()
    cpu = process_time()
    for i in range(count):
        tick = perf_counter()
        if profile == "stream":
            k, s = ("audio", audio) if i % 2 == 0 else ("video", image)
            result = await session.submit(k, replace(s, timestamp_us=i // 2 * 100000))
            queue.append(result.processing["queue_ms"])
            parts.setdefault(k, []).append((perf_counter() - tick) * 1000)
        else:
            video = (
                Sample(((j * 100000, raster) for j in range(frames)), pre_cropped=True)
                if frames
                else None
            )
            result = sdk.analyze_multimodal(
                image=image if profile not in ("short", "long") else None,
                audio=audio if profile in ("two", "three") else None,
                video=video,
                options=opts,
            )
            for k, v in result.processing["modality_ms"].items():
                parts.setdefault(k, []).append(v)
        times.append((perf_counter() - tick) * 1000)
        assert result.fusion["used"] and not result.processing["errors"], (
            result.processing
        )
        fusion.append(result.processing["fusion_ms"])
        rss = max(rss, proc.memory_info().rss)
    elapsed = perf_counter() - start
    usage = 100 * (process_time() - cpu) / elapsed
    await session.stop()
    return dict(
        count=count,
        frames=frames,
        config=asdict(opts),
        fingerprint=result.processing["config"],
        elapsed_s=elapsed,
        per_second=count / elapsed,
        cpu_percent=usage,
        sampled_peak_mib=rss / 2**20,
        latency=summary(times),
        fusion=summary(fusion),
        queue=summary(queue) if queue else None,
        modalities={k: summary(v) for k, v in parts.items()},
    )


async def main():
    cpu = platform.processor()
    if os.name == "nt":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0]
    out = dict(
        cpu=cpu,
        logical=os.cpu_count(),
        ram_gib=psutil.virtual_memory().total / 2**30,
        system=platform.platform(),
        python=platform.python_version(),
        blas=os.getenv("OPENBLAS_NUM_THREADS"),
        omp=os.getenv("OMP_NUM_THREADS"),
        profiles={},
    )
    with loaded() as sdk:
        await measure(sdk, "three", 3, 3)
        for k, n, f in [
            ("single", 100, 0),
            ("two", 100, 0),
            ("three", 50, 3),
            ("short", 10, 20),
            ("long", 3, 500),
            ("stream", 200, 0),
        ]:
            out["profiles"][k] = await measure(sdk, k, n, f)
    Path("build/fusion-performance.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out))


if __name__ == "__main__":
    asyncio.run(main())

"""Measure local signed-by-pin fixture payloads. No real media."""

import json
import os
import subprocess
import sys
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from threading import Thread
from time import perf_counter

import av
import numpy as np
import psutil
from eon_ers import ERS
from eon_ers.engine.registry import load_model

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fixture_corpus import icon  # noqa: E402


def clip():
    output = BytesIO()
    rng = np.random.default_rng(371)
    with av.open(output, mode="w", format="matroska") as container:
        track = container.add_stream("ffv1", rate=25)
        track.codec_context.width = track.codec_context.height = 48
        track.codec_context.pix_fmt = "yuv420p"
        for i in range(1000):
            rgb = np.repeat(icon(i % 3, rng)[:, :, None], 3, axis=2)
            frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            frame.pts = i
            frame.time_base = Fraction(1, 25)
            container.mux(track.encode(frame))
        container.mux(track.encode())
    return output.getvalue()


def measure(cmd, path, pin, x):
    payload = "1 123 " + " ".join(map(str, x))
    with psutil.Popen(
        [*cmd, str(path), pin, "10000"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as proc:
        peak = 0
        cpu = 0

        def sample():
            nonlocal peak, cpu
            while proc.poll() is None:
                try:
                    info = proc.memory_info()
                    peak = max(peak, getattr(info, "peak_wset", info.rss))
                    use = proc.cpu_times()
                    cpu = use.user + use.system
                except psutil.NoSuchProcess:
                    return
                from time import sleep

                sleep(0.004)

        start = perf_counter()
        watcher = Thread(target=sample)
        watcher.start()
        stdout, stderr = proc.communicate(payload, timeout=60)
        watcher.join()
        wall = perf_counter() - start
        if proc.returncode:
            raise ValueError(stderr)
    data = json.loads(stdout)
    p50, p95, p99 = np.percentile(data["times"], [50, 95, 99])
    return dict(
        load_ms=data["load"],
        p50_ms=p50,
        p95_ms=p95,
        p99_ms=p99,
        sampled_peak_rss=peak,
        cpu_percent=100 * cpu / wall,
        iterations=len(data["times"]),
    )


def main():
    results = {}
    for kind in ["vision", "audio"]:
        path = Path(
            "tests/models/registry", f"ers-{kind}-synthetic", "0.1.0", "weights.eon"
        )
        pin = json.loads(path.with_name("manifest.json").read_text())["sha256"]
        net = load_model(path, pin, experimental=True)
        cpp = (
            os.getenv("PROBE_DIR", "build/cpp")
            + "/network"
            + (".exe" if os.name == "nt" else "")
        )
        results[kind] = {
            name: measure(cmd, path, pin, net.centers[0])
            for name, cmd in [
                ("cpp", [cpp]),
                ("node", ["node", "tests/compatibility/network.mjs"]),
            ]
        }
        if kind == "vision":
            with ERS() as runtime:
                runtime.load_model(path, pin, experimental=True)
                data = clip()
                start = perf_counter()
                report = runtime.analyze_video(data, 0, pre_cropped=True, batch_size=16)
                elapsed = perf_counter() - start
                rows = report["results"]
                if len(rows) != 1000 or any(
                    r.timestamp_us != i * 40000 for i, r in enumerate(rows)
                ):
                    raise ValueError("Frame mismatch")
                results["video"] = dict(
                    frames=len(rows),
                    seconds=elapsed,
                    fps=len(rows) / elapsed,
                    accepted=sum(r.status == "success" for r in rows),
                )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

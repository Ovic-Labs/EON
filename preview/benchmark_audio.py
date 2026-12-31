"""CPU-only, warmed throughput of the actual 2 s preview workload on generated speech."""

import argparse
import json
import platform
import time
from io import BytesIO

import numpy as np
import psutil
import soundfile as sf
from scipy.signal import resample_poly

from .engine import Engine


def measure(threads, n):
    x, hz = sf.read("build/ers-speech.wav")
    x = resample_poly(x, 48000, hz)[:96000]
    buf = BytesIO()
    sf.write(buf, x, 48000, format="WAV", subtype="PCM_16")
    parts = {"audio": buf.getvalue()}
    proc = psutil.Process()
    t = time.perf_counter()
    engine = Engine(models_dir="build/ers-models", threads=threads)
    init = (time.perf_counter() - t) * 1000
    try:
        engine.run("warm", parts)
        totals = []
        model = []
        prepare = []
        memory = []
        start = time.perf_counter()
        cpu = time.process_time()
        for i in range(n):
            d = engine.run(str(i), parts)
            ms = d["timing"]["audio"]["model_inference_ms"]
            assert (
                ms and d["media"]["audio"]["processed_media"]["sample_count"] == 32000
            )
            totals.append(d["backend_ms"])
            model.append(ms)
            prepare.append(d["timing"]["audio"]["decode_and_preprocess_ms"])
            memory.append(proc.memory_info().rss)
        elapsed = time.perf_counter() - start
        result = dict(
            python=platform.python_version(),
            cpu=platform.processor(),
            logical=psutil.cpu_count(),
            input_sha256=d["input_sha256"]["audio"],
            threads=threads,
            n=n,
            init_ms=round(init, 2),
            audio_load_ms=engine.load_ms["audio"],
            peak_sampled_rss=max(memory),
            cpu_percent_one_core=round((time.process_time() - cpu) * 100 / elapsed, 2),
            windows_per_second=round(n / elapsed, 3),
            over_hop=sum(v > 1000 for v in totals),
        )
        for name, samples in [
            ("backend", totals),
            ("onnx", model),
            ("preprocess", prepare),
        ]:
            result[name + "_ms"] = {
                str(k): round(float(np.percentile(samples, k)), 3)
                for k in ([50, 95, 99] if n >= 100 else [50, 95])
            }
        print(json.dumps(result), flush=True)
    finally:
        engine.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--threads", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--count", type=int, choices=range(2, 501), default=100)
    options = parser.parse_args()
    measure(options.threads, options.count)

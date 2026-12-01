"""Measure verified ONNX graph execution with a zero tensor. Run from repository root."""

import json
import platform
import statistics
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np
from eon_ers.models.loader import ModelLoader
from eon_ers.models.manifest import ModelManifest


def benchmark(path: Path, iterations: int = 1000) -> dict:
    manifest = ModelManifest.model_validate_json(path.read_bytes())
    session, audit = ModelLoader.validate_and_load_onnx_weights(
        manifest.artifact_path, manifest, num_threads=1
    )
    tensor = session.get_inputs()[0]
    inputs = {tensor.name: np.zeros(tensor.shape, dtype=np.float32)}
    for _ in range(20):
        session.run(None, inputs)
    samples = []
    start_cpu = time.process_time()
    for _ in range(iterations):
        start = time.perf_counter_ns()
        session.run(None, inputs)
        samples.append((time.perf_counter_ns() - start) / 1e6)
    cpu = time.process_time() - start_cpu
    q = statistics.quantiles(samples, n=100, method="inclusive")
    return {
        "model_id": manifest.model_id,
        "version": manifest.version,
        "sha256": audit["sha256_checksum"],
        "provider": session.get_providers(),
        "shape": tensor.shape,
        "iterations": iterations,
        "p50_ms": q[49],
        "p95_ms": q[94],
        "p99_ms": q[98],
        "process_cpu_seconds": cpu,
    }


if __name__ == "__main__":
    models = Path("packages/ers/models")
    print(
        json.dumps(
            {
                "protocol": "graph only, one CPU thread, zero tensor, 20 warmups",
                "python": platform.python_version(),
                "architecture": platform.machine(),
                "onnxruntime": version("onnxruntime"),
                "numpy": version("numpy"),
                "models": [
                    benchmark(models / f"{name}_emotion_model.json")
                    for name in ("facial", "speech")
                ],
            },
            indent=2,
        )
    )

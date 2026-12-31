"""Single-worker synthetic repeat and cleanup check."""

import gc
import json
from pathlib import Path
from time import perf_counter

import psutil
from eon_ers.operations import Runtime
from phase4 import sources

worker = Runtime("deployment/profiles/offline.json")
image, sound, _ = sources()
proc = psutil.Process()
samples = []
start = perf_counter()
for cycle in range(20):
    worker.start(experimental=True)
    invalid = worker.analyze(image=b"invalid")
    assert invalid.status == "FAILED"
    for _ in range(500):
        result = worker.analyze(image=image, audio=sound)
        assert set(result.fusion["used"]) == {"vision", "audio"}
    assert worker.health()["ready"]
    worker.stop()
    assert not worker.health()["models"]
    gc.collect()
    samples.append(
        dict(
            cycle=cycle + 1,
            rss=proc.memory_info().rss,
            handles=proc.num_handles(),
            threads=proc.num_threads(),
        )
    )
metrics = worker.health()["metrics"]
assert metrics["requests"] == 10020 and metrics["failed"] == 20
Path("build/worker-soak.json").write_text(
    json.dumps(
        dict(seconds=perf_counter() - start, metrics=metrics, samples=samples), indent=2
    )
    + "\n"
)

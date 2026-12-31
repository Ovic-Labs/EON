"""Measure local CPU pipelines and check the generated fixture holdout."""

import json
import platform
from hashlib import sha256
from itertools import combinations
from time import perf_counter

import numpy as np
from eon_ers.engine.metrics import metrics, softmax
from eon_ers.engine.registry import load_model
from eon_ers.engine.training import forward

from scripts.fixture_corpus import corpus
from tests.media.fixtures import movie, picture, waveform

from .engine import Engine


def profile(engine, parts, n):
    times = []
    for i in range(n + 1):
        start = perf_counter()
        d = engine.run(str(i), parts)
        times.append((perf_counter() - start) * 1000)
    return dict(
        bytes={k: len(v) for k, v in parts.items()},
        first_ms=times[0],
        warm_n=n,
        median_ms=float(np.median(times[1:])),
        p95_ms=float(np.percentile(times[1:], 95)),
        status=d["estimate"]["status"],
    )


def holdout(engine):
    out = {}
    for ref in engine.sdk.catalog.refs:
        net = load_model(engine.sdk.catalog.artifact(ref), ref.pin, experimental=True)
        c = corpus(ref.modality)
        sets = {
            k: {sha256(row.tobytes()).digest() for row in x}
            for k, (x, y) in c.partitions.items()
        }
        overlaps = {
            a + "_" + b: len(sets[a] & sets[b]) for a, b in combinations(sets, 2)
        }
        x, y = c.partitions["test"]
        probs = softmax(forward(x, net.weights)[2] / net.policy.temperature)
        result = metrics(probs, y, c.labels)
        decisions = net.predict(x, [1.0] * len(x), list(range(len(x))))
        out[ref.model_id] = dict(
            version=ref.version,
            artifact_sha256=ref.pin,
            n=len(x),
            exact_feature_overlaps=overlaps,
            accepted_at_unit_quality=sum(d.prediction is not None for d in decisions),
            **{k: result[k] for k in ("ece", "brier", "loss", "reliability")},
        )
    return out


def main():
    parts = dict(vision=picture(size=(320, 240)), audio=waveform(), video=movie())
    results = dict(
        python=platform.python_version(),
        platform=platform.platform(),
        scope="generated engineering only",
    )
    for testing in (False, True):
        start = perf_counter()
        engine = Engine(
            "tests/models/registry" if testing else "", test_fixtures=testing
        )
        try:
            run = results[engine.mode] = dict(
                init_ms=(perf_counter() - start) * 1000,
                model_load_ms=engine.load_ms,
                config_sha256=engine.fingerprint,
            )
            for k, v in parts.items():
                run[k] = profile(engine, {k: v}, 20)
            run["combined"] = profile(engine, parts, 20)
            if testing:
                run["generated_holdout"] = holdout(engine)
        finally:
            engine.close()
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

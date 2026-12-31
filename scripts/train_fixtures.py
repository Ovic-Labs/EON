"""Train isolated software fixtures, export evidence and CPU payloads."""

import os
import platform
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil
from eon_ers.engine.decision import calibrate, distance
from eon_ers.engine.features import acoustic
from eon_ers.engine.metrics import metrics, softmax
from eon_ers.engine.registry import load_model, publish
from eon_ers.engine.training import Config, fit, forward, save
from fixture_corpus import corpus, tone


def timed(fn, n=200):
    fn()
    times = []
    proc = psutil.Process()
    proc.cpu_percent()
    for _ in range(n):
        t = perf_counter()
        fn()
        times.append((perf_counter() - t) * 1000)
    return dict(
        p50_ms=float(np.percentile(times, 50)),
        p95_ms=float(np.percentile(times, 95)),
        p99_ms=float(np.percentile(times, 99)),
        calls_s=n * 1000 / sum(times),
        cpu_percent=proc.cpu_percent(),
        peak_rss_bytes=getattr(proc.memory_info(), "peak_wset", None),
    )


def canonical_grid(values):
    # Only synthetic fixtures use a fixed decimal grid. BLAS, FFT and libm
    # implementations can differ at the last bits of float64, even on x86.
    # Passing through integers also gives signed zeros the same encoding.
    if not np.all(np.isfinite(values)) or np.any(np.abs(values) > 100):
        raise ValueError("Invalid synthetic parameters")
    scale = 10**7
    return np.rint(values * scale).astype(np.int64) / scale


def train(root, kind):
    c = corpus(kind)
    cfg = Config(lr=0.008, epochs=50, patience=15)
    w, meta = fit(c, cfg, root / "experiments" / kind, kind + "_fixture")
    w = [canonical_grid(a) for a in w]
    policy, centers, cal = calibrate(c, w)
    centers = canonical_grid(centers)
    policy = type(policy)(**{k: round(v, 7) for k, v in asdict(policy).items()})
    cal["policy"] = asdict(policy)
    x, y = c.partitions["test"]

    def evaluate(features, weights=w, temp=policy.temperature):
        return metrics(softmax(forward(features, weights)[2] / temp), y, c.labels)

    rng = np.random.default_rng(417)
    stress = {}
    if kind == "audio":
        for name, noise, gain in [("noise", 0.06, 0.4), ("low_gain", 0.002, 0.035)]:
            xx = np.stack(
                [acoustic(tone(label, rng, noise, gain), cfg.side)[0] for label in y]
            )
            stress[name] = evaluate(xx)
    else:
        for name, xx in [
            ("darker", x * 0.60),
            ("noise", np.clip(x + rng.normal(0, 0.12, x.shape), 0, 1)),
        ]:
            stress[name] = evaluate(xx)
    compressed = [np.rint(a / (np.max(abs(a)) or 1) * 127).astype(np.int8) for a in w]
    restored = [
        b.astype(np.float32) * np.float32((np.max(abs(a)) or 1) / 127)
        for a, b in zip(w, compressed, strict=True)
    ]
    quant = evaluate(x.astype(np.float32), restored)
    baseline = evaluate(x)
    evidence = dict(
        before_temperature=evaluate(x, temp=1),
        test=baseline,
        calibration=cal,
        stress=stress,
        quantized=quant,
        quantization_within_limit=quant["accuracy"] >= baseline["accuracy"] - 0.01
        and quant["macro_f1"] >= baseline["macro_f1"] - 0.01,
    )
    path, pin = publish(root / "registry", c, w, centers, policy, meta, evidence)
    model = load_model(path, pin, experimental=True)
    quality = [1.0] * len(x)
    results = model.predict(x, quality, [0] * len(x))
    rejected = [i for i, r in enumerate(results) if r.status != "success"]
    ood = rng.random(x.shape)
    ood_rows = model.predict(ood, quality, [0] * len(x))
    p = softmax(forward(x, w)[2] / policy.temperature)
    analysis = dict(
        accepted=len(x) - len(rejected),
        rejected=len(rejected),
        low_confidence=int((p.max(1) < policy.minimum).sum()),
        ood_rejected=sum(r.status == "abstained" for r in ood_rows),
        max_distance=float(distance(x, centers).max()),
        error_rows=np.flatnonzero(p.argmax(1) != y).tolist(),
        abstention_rows=rejected,
    )

    def batch():
        return model.predict(x, quality, [0] * len(x))

    f32 = [a.astype(np.float32) for a in w]
    xx = x.astype(np.float32)
    perf = dict(
        size_bytes=path.stat().st_size,
        load=timed(lambda: load_model(path, pin, experimental=True), 30),
        single=timed(lambda: model.predict(x[:1], [1.0], [0])),
        batch48=timed(batch),
        raw64=timed(lambda: forward(x, w)),
        raw32=timed(lambda: forward(xx, f32)),
        float32_metrics=evaluate(xx, f32),
        int8_restored32=timed(lambda: forward(xx, restored)),
        int8_parameters_bytes=sum(a.nbytes + 4 for a in compressed),
    )
    result = dict(
        id=model.model_id,
        version=model.version,
        pin=pin,
        run=meta,
        evaluation=evidence,
        analysis=analysis,
        performance=perf,
    )
    save(root / (kind + ".json"), result)
    print(kind, pin, baseline["accuracy"], analysis, flush=True)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=False)
    save(
        root / "environment.json",
        dict(
            os=platform.platform(),
            processor=platform.processor(),
            cores=os.cpu_count(),
            ram=psutil.virtual_memory().total,
            python=platform.python_version(),
            versions={
                n: version(n) for n in ("numpy", "av", "scipy", "psutil", "soundfile")
            },
            threads={
                name: os.getenv(name)
                for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")
            },
        ),
    )
    for kind in ("vision", "audio"):
        train(root, kind)

"""Directional fixtures only. Pair visual class i with tone class 2-i."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from eon_ers import ERS
from eon_ers.engine.metrics import metrics
from eon_ers.media import Context, vision
from eon_ers.multimodal.normalize import CATEGORIES, MAPPING
from eon_ers.multimodal.pipeline import KINDS, Options, Sample, analyze
from eon_ers.multimodal.request import STRATEGIES
from fixture_corpus import icon, tone


def loaded():
    sdk = ERS()
    for k, (pin, _, _) in MAPPING.items():
        sdk.load_model(
            Path("tests/models/registry") / f"ers-{k}-synthetic/0.1.0/weights.eon",
            pin,
            experimental=True,
        )
    return sdk


def fixture(sdk, rng, i, stress=""):
    def image(t):
        x = icon(i, rng)
        if stress == "dark":
            x = x // 16
        if stress == "occlusion":
            x[24:] = 0
        if stress == "bad_video" and t:
            x[:] = 100
        return sdk.analyze_image(
            vision.Picture(x[:, :, None], {"color_space": "GRAY"}),
            pre_cropped=True,
            timestamp_us=t,
        )

    v = image(0)
    a = tone(
        i if stress == "conflict" else 2 - i,
        rng,
        noise=0.25 if stress == "noise" else 0.001,
        gain=0.0001 if stress == "quiet" else 0.4,
    )
    sound = sdk.analyze_audio(
        (np.clip(a, -1, 1) * 32767).astype("<i2").tobytes(),
        pcm=(16000, 1, "s16le"),
        timestamp_us=4000000 if stress == "offset" else 0,
    )
    times = (
        [100000]
        if stress == "short"
        else [100000, 210000, 560000]
        if stress == "vfr"
        else [100000, 200000, 300000]
    )
    return dict(
        vision=Sample(v),
        audio=Sample(sound),
        video=Sample([replace(image(t), modality="video") for t in times]),
    )


def measure(sdk, cases, o, omit=""):
    results = [
        analyze(
            sdk, {k: v for k, v in inputs.items() if k in o.enabled and k != omit}, o
        )
        for inputs in cases
    ]
    assert all(r.status != "FAILED" for r in results)
    chosen = [
        (i % 3, r.fusion["scores"])
        for i, r in enumerate(results)
        if r.estimated_signals["category"] in CATEGORIES
    ]
    report = dict(
        config=o.fingerprint(Context(sdk.config)),
        count=len(results),
        selected=len(chosen),
        coverage=len(chosen) / len(results),
        conflicts=sum(
            r.conflict["status"] == "SIGNIFICANT_DISAGREEMENT" for r in results
        ),
        used={k: sum(k in r.fusion["used"] for r in results) for k in KINDS},
        risk=None,
    )
    if chosen:
        y, p = map(np.array, zip(*chosen, strict=False))
        report["selected_metrics"] = metrics(p, y, CATEGORIES)
        report["risk"] = 1 - report["selected_metrics"]["accuracy"]
        report["class_brier"] = ((p - np.eye(3)[y]) ** 2).mean(0).tolist()
    return report


def main(output="build/evaluation.json"):
    with loaded() as sdk:

        def generate(stress):
            rng = np.random.default_rng(407)
            return [fixture(sdk, rng, i % 3, stress) for i in range(48)]

        base = generate("")
        out = {
            "+".join(k): measure(sdk, base, Options(enabled=k))
            for k in [(a,) for a in KINDS]
            + [tuple(b for b in KINDS if b != a) for a in KINDS]
            + [KINDS]
        }
        for strategy in STRATEGIES:
            out[strategy] = measure(sdk, base, Options(strategy=strategy))
        for k in KINDS:
            out["missing_" + k] = measure(sdk, base, Options(), k)
        for stress in (
            "dark",
            "occlusion",
            "bad_video",
            "noise",
            "quiet",
            "offset",
            "short",
            "vfr",
            "conflict",
        ):
            out[stress] = measure(sdk, generate(stress), Options())
        for k, v in out.items():
            print(k, v["selected"], v["risk"], v["conflicts"])
        Path(output).write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()

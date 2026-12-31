"""Procedural engineering fixtures. Never human training or evaluation data."""

import numpy as np
from eon_ers.engine.data import Corpus
from eon_ers.engine.features import visual
from eon_ers.media import Context, vision


def icon(label: int, rng: np.random.Generator) -> np.ndarray:
    y, x = np.mgrid[:48, :48]
    x = x - 24 - rng.integers(-2, 3)
    y = y - 24 - rng.integers(-2, 3)
    curve = (label - 1) * (0.04 + rng.random() * 0.02)
    stroke = ((abs(x) < 13) & (abs(y - 8 - curve * (x**2 - 60)) < 2)) | (
        (abs(abs(x) - 8) < 3) & (abs(y + 9) < 3)
    )
    return np.clip(
        np.where(stroke, 42, 201) + rng.normal(0, 4, (48, 48)) + rng.integers(-15, 16),
        0,
        255,
    ).astype(np.uint8)


def corpus(kind: str, side: int = 16) -> Corpus:
    labels = (
        ("icon_up", "icon_flat", "icon_down")
        if kind == "vision"
        else ("tone_down", "tone_level", "tone_up")
    )
    sets = {}
    for seed, (part, count) in enumerate(
        (("train", 36), ("validation", 12), ("calibration", 12), ("test", 16)), 123
    ):
        rng = np.random.default_rng(seed)
        xs = []
        ys = []
        for y in range(3):
            for _ in range(count):
                if kind == "vision":
                    rgb = np.repeat(icon(y, rng)[:, :, None], 3, axis=2)
                    pic = vision.Picture(rgb, {"color_space": "RGB"})
                    x = visual(pic, side, Context())[0]
                else:
                    x = audio_fixture(y, rng, side)
                xs.append(x)
                ys.append(y)
        sets[part] = (np.stack(xs), np.asarray(ys, dtype=np.int64))
    return Corpus(
        kind,
        labels,
        dict(
            dataset_id="generated_" + kind,
            version="1.0.0",
            scope="synthetic",
            license_ref="local_engineering_only",
            seeds=[123, 124, 125, 126],
        ),
        sets,
    )


def tone(label, rng, noise=0.001, gain=0.4):
    t = np.arange(16000) / 16000
    base = rng.uniform(600, 850)
    slope = (label - 1) * rng.uniform(650, 900)
    phase = 2 * np.pi * (base * t + 0.5 * slope * (t * t - t))
    return gain * np.sin(phase) + rng.normal(0, noise, len(t))


def audio_fixture(y, rng, side):
    from eon_ers.engine.features import acoustic

    return acoustic(tone(y, rng), side)[0]

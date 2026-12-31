"""Validated CPU features. The vision caller owns localization."""

import numpy as np

from ..media import vision
from ..media.common import Context, check, integer
from .data import Array


def grid(x: Array, side: int) -> Array:
    check(
        isinstance(x, np.ndarray)
        and x.dtype.kind == "f"
        and x.ndim == 2
        and x.shape[1] == side * side
        and 1 <= len(x) <= 256,
        "Expected bounded batch of flat grids",
    )
    check(bool(np.all((x >= 0) & (x <= 1))), "Expected finite unit features")
    return x.astype(float, copy=False)


def visual(
    picture: vision.Picture,
    side: int,
    ctx: Context,
    box: tuple[int, int, int, int] | None = None,
) -> tuple[Array, float]:
    integer(side, 12, 32)
    x = picture.pixels
    check(x.ndim == 3 and x.shape[-1] in (1, 3) and x.dtype in (np.uint8, np.float32))
    if box is not None:
        a, b, c, d = box
        check(
            all(type(v) is int for v in box)
            and 0 <= a < c <= x.shape[1]
            and 0 <= b < d <= x.shape[0],
            "Invalid face crop",
        )
        x = x[b:d, a:c]
    if x.dtype == np.float32:
        check(bool(np.all((x >= 0) & (x <= 1))))
        x = np.rint(x * 255).astype(np.uint8)
    if x.shape[2] == 1:
        x = np.asarray(np.repeat(x, 3, axis=2), dtype=np.uint8)
    elif picture.report["color_space"] == "BGR":
        x = x[:, :, ::-1]
    raster = vision.Raster(np.ascontiguousarray(x, dtype=np.uint8))
    reduced = vision.preprocess(
        raster, vision.Profile((side, side), "GRAY", "stretch"), ctx
    )
    q = reduced.report["quality"]
    quality = min(1.0, q["contrast"] / 0.1, min(x.shape[:2]) / side) * (
        1 - q["exposure_ratio"]
    )
    return reduced.pixels.reshape(-1).astype(float), float(quality)


def acoustic(samples: Array, side: int) -> tuple[Array, float]:
    integer(side, 12, 32)
    check(
        isinstance(samples, np.ndarray)
        and samples.ndim == 1
        and 0 < len(samples) <= 64000
        and samples.dtype.kind == "f"
    )
    check(bool(np.isfinite(samples).all() and np.abs(samples).max() <= 2))
    quality = (
        0.0
        if len(samples) < 4000
        else float(((np.abs(samples) > 0.001) & (np.abs(samples) < 0.999)).mean())
    )
    signal = np.pad(samples, (0, max(0, 400 + 160 * (side - 1) - len(samples))))
    windows = np.lib.stride_tricks.sliding_window_view(signal, 400)[::160]
    power = np.abs(np.fft.rfft(windows * np.hanning(400), 512) / 400) ** 2
    edges = 700 * np.expm1(
        np.linspace(np.log1p(60 / 700), np.log1p(7600 / 700), side + 2)
    )
    freq = np.fft.rfftfreq(512, 1 / 16000)[:, None]
    filters = np.maximum(
        0,
        np.minimum(
            (freq - edges[:-2]) / np.diff(edges)[:-1],
            (edges[2:] - freq) / np.diff(edges)[1:],
        ),
    )
    bands = power @ filters
    pooled = np.stack([v.mean(axis=0) for v in np.array_split(bands, side)])
    return np.asarray(
        np.clip((10 * np.log10(pooled + 1e-10) + 90) / 90, 0, 1).flatten(), dtype=float
    ), quality

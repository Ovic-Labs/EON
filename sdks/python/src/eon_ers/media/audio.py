from dataclasses import dataclass
from io import BytesIO
from math import gcd
from struct import unpack_from
from typing import Iterator, Protocol

import numpy as np
import soundfile as sf
from numpy.typing import NDArray
from scipy.signal import resample_poly

from ..errors import InvalidInputError, UnsupportedOperationError
from .common import Context, Report, Source, check, integer, load, metadata

Samples = NDArray[np.float32]


def describe(count: int, rate: int, channels: int) -> Report:
    integer(rate, 8000, 192000)
    integer(channels, 1, 8)
    integer(count, 1, 600 * rate)
    return dict(
        sample_count=count,
        sample_rate=rate,
        channels=channels,
        duration_us=count * 1000000 // rate,
    )


def quality(samples: Samples) -> Report:
    check(bool(np.isfinite(samples).all()), "Nonfinite samples")
    amplitude = np.abs(samples)
    return dict(
        peak=float(amplitude.max()),
        rms=float(np.sqrt(np.square(samples, dtype=np.float64).mean())),
        clipping_ratio=float((amplitude >= 32767 / 32768).mean()),
        silence_ratio=float((amplitude < 0.001).mean()),
    )


def raw(data: bytes, rate: int, channels: int, fmt: str, ctx: Context) -> Samples:
    ctx.size(len(data))
    check(fmt in ("s16le", "f32le"))
    dtype = np.dtype("<i2" if fmt == "s16le" else "<f4")
    integer(channels, 1, 8)
    check(len(data) % (channels * dtype.itemsize) == 0, "Incomplete PCM frame")
    describe(len(data) // (channels * dtype.itemsize), rate, channels)
    ctx.guard(len(data) * 14)
    x = np.frombuffer(data, dtype=dtype).reshape(-1, channels).astype(np.float32)
    if fmt == "s16le":
        x /= 32768
    check(bool(np.isfinite(x).all() and np.abs(x).max() <= 1), "Invalid PCM amplitude")
    return x


def measure_pcm(
    data: bytes,
    sample_rate: int,
    channels: int,
    source_id: str = "audio",
    timestamp_us: int = 0,
    context: Context | None = None,
) -> Report:
    ctx = context or Context()
    x = raw(load(data, ctx), sample_rate, channels, "s16le", ctx)
    metrics = quality(x)
    ctx.guard()
    return {
        **metadata(source_id, timestamp_us),
        **describe(len(x), sample_rate, channels),
        "quality": metrics,
    }


def _wav_layout(data: bytes) -> None:
    """Reject truncated or inconsistent chunks before asking libsndfile to decode."""
    at = 12
    block = payload = 0
    for _ in range(512):
        if at == len(data):
            break
        check(at + 8 <= len(data), "Incomplete chunk")
        tag = data[at : at + 4]
        size = int.from_bytes(data[at + 4 : at + 8], "little")
        at += 8
        end = at + size
        check(end <= len(data), "Incomplete WAV payload")
        if tag == b"fmt ":
            check(not block and size >= 16)
            codec, channels, rate, throughput, block, bits = unpack_from(
                "<HHIIHH", data, at
            )
            if codec in (1, 3, 0xFFFE):  # PCM, IEEE float, extensible
                check(
                    bits > 0 and block == channels * ((bits + 7) // 8),
                    "Invalid WAV frame size",
                )
                check(throughput == rate * block, "Invalid WAV byte rate")
            check(block > 0)
        elif tag == b"data":
            check(block > 0 and not payload and size > 0 and size % block == 0)
            payload = size
        at = end + (size % 2 if end < len(data) else 0)
    check(at == len(data) and payload > 0)


def decode(
    data: bytes, ctx: Context, *, max_seconds: int = 600
) -> tuple[Samples, int, str, str]:
    ctx.size(len(data))
    if data.startswith(b"RIFF"):
        check(
            data[8:12] == b"WAVE"
            and int.from_bytes(data[4:8], "little") + 8 == len(data),
            "Invalid WAV length",
        )
        _wav_layout(data)
    elif not data.startswith(b"fLaC"):
        raise UnsupportedOperationError("Use WAV, FLAC or explicit PCM")
    try:
        with sf.SoundFile(BytesIO(data)) as file:
            check(file.format in ("WAV", "WAVEX", "FLAC"))
            check(file.frames <= max_seconds * file.samplerate, "Audio duration limit")
            describe(file.frames, file.samplerate, file.channels)
            ctx.guard(file.frames * file.channels * 28 + len(data))
            samples = file.read(file.frames, dtype="float32", always_2d=True)
            check(
                len(samples) == file.frames
                and bool(np.isfinite(samples).all())
                and float(np.abs(samples).max()) <= 1
            )
            return samples, file.samplerate, file.format, file.subtype
    except (sf.LibsndfileError, ValueError, OverflowError):
        raise InvalidInputError("Corrupt audio") from None


@dataclass
class Audio:
    samples: Samples
    report: Report

    def segments(
        self, window_ms: int = 20, hop_ms: int | None = None
    ) -> Iterator[tuple[int, int, Samples]]:
        rate = self.report["sample_rate"]
        step = (
            integer(hop_ms if hop_ms is not None else window_ms, 1, 600000)
            * rate
            // 1000
        )
        size = integer(window_ms, 1, 600000) * rate // 1000
        start = self.report["timestamp_us"]
        for a in range(0, len(self.samples), step):
            b = min(len(self.samples), a + size)
            yield (
                start + a * 1000000 // rate,
                start + b * 1000000 // rate,
                self.samples[a:b],
            )


def resample(x: Samples, rate: int, target: int, ctx: Context) -> Samples:
    integer(target, 8000, 192000)
    integer(rate, 8000, 192000)
    factor = gcd(rate, target)
    ctx.guard(x.nbytes * (4 + 6 * target // rate) + max(rate, target) // factor * 640)
    return np.asarray(
        resample_poly(x, target // factor, rate // factor, axis=0), dtype=np.float32
    )


def process(
    source: Source,
    *,
    pcm: tuple[int, int, str] | None = None,
    target_rate: int | None = None,
    mono: bool = False,
    normalize: bool = False,
    max_seconds: int = 600,
    source_id: str = "audio",
    timestamp_us: int = 0,
    context: Context | None = None,
) -> Audio:
    ctx = context or Context()
    check(type(mono) is bool and type(normalize) is bool)
    integer(max_seconds, 1, 600)
    report = metadata(source_id, timestamp_us)
    data = load(source, ctx)
    if pcm is not None:
        check(isinstance(pcm, tuple) and len(pcm) == 3)
        rate, channels, fmt = pcm
        x = raw(data, rate, channels, fmt, ctx)
        check(len(x) <= rate * max_seconds, "Audio duration limit")
        container = "PCM"
    else:
        x, rate, container, fmt = decode(data, ctx, max_seconds=max_seconds)
    original = describe(len(x), rate, x.shape[1])
    original["sample_format"] = fmt
    metrics = quality(x)
    # Contrast between quiet and loud 20 ms windows, undefined on short/silent input.
    size = rate // 50
    frames = len(x) // size
    snr = None
    if frames >= 2:
        power = (
            np.square(x[: frames * size], dtype=np.float64)
            .reshape(frames, -1)
            .mean(axis=1)
        )
        floor, high = np.percentile(power, [10, 90])
        if floor > 0 and high > floor:
            snr = float(10 * np.log10(high / floor))
    metrics.update(snr_db=snr, corrupted=False, rate_valid=True, channels_valid=True)
    history = [f"decode:{fmt}->float32"]
    if mono and x.shape[1] > 1:
        x = x.mean(axis=1, keepdims=True)
        history.append("mean:mono")
    if target_rate is not None:
        integer(target_rate, 8000, 192000)
    if target_rate is not None and target_rate != rate:
        x = resample(x, rate, target_rate, ctx)
        history.append(f"polyphase:{rate}->{target_rate}")
        rate = target_rate
    if normalize:
        peak = float(np.abs(x).max())
        if peak:
            x = x / peak
        history.append(f"peak:{peak}")
    check(bool(np.isfinite(x).all()))
    n = x.shape[1]
    report.update(
        **describe(len(x), rate, n),
        original=original,
        source_format=container,
        sample_format="float32",
        layout={1: "mono", 2: "stereo"}.get(n, "interleaved"),
        quality=metrics,
        history=history,
    )
    ctx.guard()
    return Audio(x, report)


@dataclass(frozen=True)
class Activity:
    start_us: int
    end_us: int
    confidence: float | None = None


class VAD(Protocol):
    def intervals(self, audio: Audio) -> list[Activity]: ...


def activity(audio: Audio, provider: VAD | None = None) -> list[Activity]:
    if provider is None:
        raise UnsupportedOperationError("Supply a reviewed VAD")
    intervals = provider.intervals(audio)
    start = audio.report["timestamp_us"]
    end = start + audio.report["duration_us"]
    for item in intervals:
        check(
            start <= item.start_us < item.end_us <= end
            and (item.confidence is None or 0 <= item.confidence <= 1)
        )
        start = item.end_us
    return intervals

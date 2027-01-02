"""Local signal measurements independent of expression model availability."""

from hashlib import sha256
from importlib import import_module
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

import numpy as np
from numpy.typing import NDArray

from .errors import InvalidInputError, ResourceError
from .media import audio, vision
from .media.common import Context, Report, check
from .media.video import Stream

cv2: Any = import_module("cv2")
webrtcvad: Any = import_module("webrtcvad")
# OpenCV ships the same cascade XML with LF or CRLF. Verify exact bytes and
# report the digest of the installed artifact rather than normalizing its input.
CASCADE_PINS = frozenset(
    {
        "0f7d4527844eb514d4a4948e822da90fbb16a34a0bbbbc6adc6498747a5aafb0",
        "a71c83e9d0ffd53a00fdb3f1fd91905149d8d001e1076eabc32f2edb945f8ef3",
    }
)


def ms(start: float) -> float:
    return (perf_counter() - start) * 1000


def read_image(
    data: bytes, ctx: Context, background: tuple[int, int, int] = (255, 255, 255)
) -> tuple[vision.Picture, Report, Report]:
    profile = vision.Profile(normalize=False, background=background)
    start = perf_counter()
    raster = vision.decode(data, ctx, profile)
    decode = ms(start)
    start = perf_counter()
    picture = vision.preprocess(raster, profile, ctx)
    h, w = picture.pixels.shape[:2]
    src = dict(
        **picture.report["original"],
        format=raster.format,
        orientation=raster.orientation,
        has_alpha=raster.transparency is not None,
    )
    quality = dict(
        picture.report["quality"],
        transparency=raster.transparency,
        decodable=True,
        compression_artifacts=None,
    )
    info = dict(
        original_media=src,
        processed_media=dict(width=w, height=h, mode="RGB8"),
        quality_metrics=quality,
        preprocessing_operations=picture.report["history"],
        processed_sha256=sha256(picture.pixels).hexdigest(),
    )
    return picture, info, dict(decode_ms=decode, preprocess_ms=ms(start))


class Detector:
    """OpenCV frontal proposals in oriented image coordinates, without identity or confidence."""

    def __init__(self) -> None:
        self.net: Any = None
        self.digest: str | None = None
        if not hasattr(cv2, "CascadeClassifier"):
            return
        path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        if (
            path.is_file()
            and not path.is_symlink()
            and path.stat().st_size < 2_000_000
            and (digest := sha256(path.read_bytes()).hexdigest()) in CASCADE_PINS
        ):
            candidate = cv2.CascadeClassifier(str(path))
            if not candidate.empty():
                self.net = candidate
                self.digest = digest

    def detect(self, pixels: NDArray[np.uint8] | NDArray[np.float32]) -> Report:
        if self.net is None:
            return dict(status="DETECTOR_UNAVAILABLE", boxes=None)
        h, w = pixels.shape[:2]
        scale = min(1, 640 / max(w, h))
        gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
        if scale < 1:
            gray = cv2.resize(
                gray,
                (max(1, round(w * scale)), max(1, round(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        boxes = []
        for x, y, bw, bh in self.net.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24)
        ):
            x0, y0 = (
                round(int(x) * w / gray.shape[1]),
                round(int(y) * h / gray.shape[0]),
            )
            x1, y1 = (
                min(w, round(int(x + bw) * w / gray.shape[1])),
                min(h, round(int(y + bh) * h / gray.shape[0])),
            )
            check(0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h)
            boxes.append(
                dict(
                    x=x0,
                    y=y0,
                    width=x1 - x0,
                    height=y1 - y0,
                    center=[(x0 + x1) / (2 * w), (y0 + y1) / (2 * h)],
                    area_fraction=(x1 - x0) * (y1 - y0) / (w * h),
                )
            )
        status = (
            "MULTIPLE_FACES"
            if len(boxes) > 1
            else "LOW_RESOLUTION"
            if min(w, h) < 24
            else "NO_FACE_DETECTED"
            if not boxes
            else "FACE_TOO_SMALL"
            if min(boxes[0]["width"], boxes[0]["height"]) < 48
            else "FACE_DETECTED"
        )
        return dict(
            status=status,
            boxes=boxes,
            detector_sha256=self.digest,
            search_size=[gray.shape[1], gray.shape[0]],
        )


def acoustic_profile(sound: audio.Audio, ctx: Context) -> Report:
    samples = sound.samples[:, 0]
    check(0 < len(samples) <= 64000)
    vad = webrtcvad.Vad(2)
    windows: list[Report] = []
    pitches = []
    for offset in range(0, len(samples) - 319, 320):
        ctx.guard()
        frame = samples[offset : offset + 320].astype(float)
        rms = float(np.sqrt(np.mean(frame**2)))
        speech = vad.is_speech(
            np.rint(frame.clip(-1, 1) * 32767).astype("<i2").tobytes(), 16000
        )
        pitch = None
        if rms > 0.001 and offset >= 320:
            segment = samples[offset - 320 : offset + 320].astype(float)
            segment -= segment.mean()
            ac = np.correlate(segment, segment, mode="full")[639:]
            peaks = (
                np.flatnonzero((ac[40:267] > ac[39:266]) & (ac[40:267] >= ac[41:268]))
                + 40
            )
            if len(peaks):
                lag = int(peaks[ac[peaks].argmax()])
                if ac[lag] > 0.5 * ac[0]:
                    pitch = 16000 / lag
                    pitches.append(pitch)
        windows.append(
            dict(
                start_us=offset * 1000000 // 16000,
                rms=rms,
                speech_activity=speech,
                periodicity_hz=pitch,
            )
        )
    # Exclude WebRTC hangover on quiet frames when counting usable speech.
    usable = [w["speech_activity"] and w["rms"] >= 0.003 for w in windows]
    levels = np.array([w["rms"] for w in windows])
    contrast = None
    if len(levels) >= 10:
        low, high = np.percentile(levels, [10, 90])
        if low > 0 and high >= low:
            contrast = float(20 * np.log10(high / low))
    return dict(
        usable_voice_ms=20 * sum(usable),
        trailing_voice_ms=20 * sum(usable[-50:]),
        level_contrast_db=contrast,
        vad="WebRTC mode 2",
        window_ms=20,
        windows=windows,
        speech_fraction=sum(x["speech_activity"] for x in windows) / len(windows)
        if windows
        else None,
        median_periodicity_hz=float(np.median(pitches)) if pitches else None,
        variation_hz=float(np.std(pitches)) if pitches else None,
        unscored_samples=len(samples) % 320,
    )


def inspect_audio(
    data: bytes, ctx: Context, consume: Callable[[Any, Report], None] | None = None
) -> tuple[Report, Report]:
    start = perf_counter()
    sound = audio.process(
        data, target_rate=16000, mono=True, context=ctx, max_seconds=4
    )
    prep = ms(start)
    start = perf_counter()
    r = sound.report
    info = dict(
        original_media=dict(**r["original"], format=r["source_format"]),
        processed_media=dict(
            sample_rate=16000,
            channels=1,
            sample_count=len(sound.samples),
            format="f32le",
        ),
        quality_metrics=r["quality"],
        preprocessing_operations=r["history"],
        processed_sha256=sha256(
            sound.samples.astype("<f4", copy=False).tobytes()
        ).hexdigest(),
        acoustics=acoustic_profile(sound, ctx),
        processed_quality=audio.quality(sound.samples),
    )
    timing = dict(decode_and_preprocess_ms=prep, feature_ms=ms(start))
    if consume:
        consume(sound.samples[:, 0], info)
    return info, timing


def inspect_video(
    data: bytes,
    ctx: Context,
    detector: Any,
    progress: Callable[[int, int], None],
    interval_ms: int = 200,
    consume: Callable[[Any, Report, int, int], None] | None = None,
) -> tuple[Report, Report]:
    start = perf_counter()
    check(200 <= interval_ms <= 5000)
    digest = sha256()
    frames: list[Report] = []
    next_us = 0
    detect_ms = 0.0
    with Stream(data, max_frames=1801, context=ctx) as stream:
        while True:
            try:
                frame = next(stream)
            except StopIteration:
                break
            except InvalidInputError:
                if not frames:
                    raise
                # Retain the completed prefix and report a partial decode.
                break
            if frame.index >= 1800 or frame.timestamp_us > 60_000_000:
                raise ResourceError("Clip limit")
            if frame.timestamp_us < next_us:
                continue
            if len(frames) >= 300:
                raise ResourceError("Sample limit")
            stamp = frame.timestamp_us
            next_us = stamp + interval_ms * 1000
            pixels = frame.picture.pixels
            digest.update(stamp.to_bytes(8, "big"))
            digest.update(pixels)
            t = perf_counter()
            face = detector.detect(pixels)
            detect_ms += ms(t)
            if consume:
                consume(pixels, face, stamp, frame.index)
            frames.append(
                dict(
                    index=frame.index,
                    timestamp_us=stamp,
                    face_detection=face,
                    quality_metrics=frame.picture.report["quality"],
                )
            )
            progress(len(frames), stamp)
        report = stream.report
    check(bool(frames))
    count = len(frames)
    info = dict(
        original_media={
            k: report[k]
            for k in (
                "source_format",
                "codec",
                "width",
                "height",
                "fps",
                "frame_count",
                "duration_us",
            )
        },
        processed_media=dict(format="RGB8", frames=count),
        preprocessing_operations=report["history"] + [f"sample:{interval_ms}ms"],
        processed_sha256=digest.hexdigest(),
        quality_metrics=report["quality"],
        frames=frames,
        selected=count,
        decoded=report["decoded"],
        skipped=report["decoded"] - count,
        sampled_fps=1000 * count / ms(start),
        status="PARTIAL"
        if report["status"] != "processed"
        else "INSUFFICIENT_FRAMES"
        if count < 2
        else "PROCESSED",
    )
    return info, dict(face_detection_ms=detect_ms)

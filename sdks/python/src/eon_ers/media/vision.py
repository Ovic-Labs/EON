from dataclasses import dataclass
from typing import Protocol
from zlib import crc32

import av
import numpy as np
from numpy.typing import NDArray

from ..errors import InvalidInputError, UnsupportedOperationError
from .common import Context, Report, Source, check, identifier, integer, load, metadata
from .orientation import orientation


@dataclass(frozen=True)
class Profile:
    size: tuple[int, int] | None = None
    color: str = "RGB"
    fit: str = "contain"
    normalize: bool = True
    background: tuple[int, int, int] = (255, 255, 255)

    def __post_init__(self) -> None:
        check(
            self.color in ("RGB", "BGR", "GRAY")
            and self.fit in ("contain", "stretch")
            and type(self.normalize) is bool
        )
        check(
            type(self.background) is tuple
            and len(self.background) == 3
            and all(type(c) is int and 0 <= c <= 255 for c in self.background)
        )
        if self.size is not None:
            check(isinstance(self.size, tuple) and len(self.size) == 2)
            for n in self.size:
                integer(n, 1, 8192)


@dataclass
class Picture:
    pixels: NDArray[np.float32] | NDArray[np.uint8]
    report: Report


def dimensions(width: int, height: int, profile: Profile, ctx: Context) -> None:
    integer(width, 1, 8192)
    integer(height, 1, 8192)
    w, h = profile.size or (width, height)
    ctx.guard(40 * width * height + 20 * w * h + ctx.config.max_input_bytes)


@dataclass
class Raster:
    rgb: NDArray[np.uint8]
    format: str = "frame"
    mode: str = "rgb24"
    orientation: int = 1
    transparency: Report | None = None


def inspect(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xff\xd8"):
        check(data.endswith(b"\xff\xd9"), "Incomplete JPEG")
        return "JPEG", "mjpeg"
    if data.startswith(b"\x89PNG"):
        check(data[:8] == b"\x89PNG\r\n\x1a\n")
        offset = 8
        kind = b""
        chunks = 0
        while offset < len(data):
            chunks += 1
            check(chunks <= 65536)
            end = offset + 8 + int.from_bytes(data[offset : offset + 4], "big")
            kind = data[offset + 4 : offset + 8]
            check(
                kind != b"acTL"
                and end + 4 <= len(data)
                and crc32(data[offset + 4 : end])
                == int.from_bytes(data[end : end + 4], "big"),
                "Invalid PNG chunk",
            )
            offset = end + 4
        check(kind == b"IEND")
        return "PNG", "png"
    if data.startswith(b"BM"):
        check(int.from_bytes(data[2:6], "little") == len(data))
        return "BMP", "bmp"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        check(int.from_bytes(data[4:8], "little") + 8 == len(data))
        check(data[12:16] != b"VP8X" or (len(data) > 20 and not data[20] & 2))
        return "WEBP", "webp"
    raise UnsupportedOperationError("Use JPEG, PNG, WebP or BMP")


def decode(data: bytes, ctx: Context, profile: Profile = Profile()) -> Raster:
    ctx.size(len(data))
    fmt, codec = inspect(data)
    if fmt == "PNG":
        dimensions(
            int.from_bytes(data[16:20], "big"),
            int.from_bytes(data[20:24], "big"),
            profile,
            ctx,
        )
    try:
        decoder = av.CodecContext.create(codec, "r")
        decoder.thread_count = 1
        budget = (ctx.config.memory_limit_mb * 1048576 - len(data)) // 40
        decoder.options = {
            "max_pixels": str(max(1, min(8192**2, budget))),
            "err_detect": "explode",
        }
        frames = decoder.decode(av.Packet(data))
        if len(frames) != 1 or not isinstance(frames[0], av.VideoFrame):
            raise InvalidInputError("Invalid image frame")
        check(not frames[0].is_corrupt)
        frame = frames[0]
        dimensions(frame.width, frame.height, profile, ctx)
        tag = orientation(data, fmt)
        alpha = (
            any(c.is_alpha for c in frame.format.components)
            or frame.format.name == "pal8"
        )
        transparency = None
        if alpha:
            rgba = frame.to_ndarray(format="rgba").astype(np.uint16)
            a = rgba[:, :, 3:4]
            transparency = dict(
                nonopaque_fraction=float((a < 255).mean()),
                transparent_fraction=float((a == 0).mean()),
                background=list(profile.background),
            )
            rgb = (
                (
                    rgba[:, :, :3] * a
                    + np.asarray(profile.background, dtype=np.uint16) * (255 - a)
                    + 127
                )
                // 255
            ).astype(np.uint8)
        else:
            rgb = np.asarray(frame.to_ndarray(format="rgb24"), dtype=np.uint8)
        if tag >= 5:
            rgb = rgb.transpose(1, 0, 2)
        if tag in (2, 3, 6, 7):
            rgb = rgb[:, ::-1]
        if tag in (3, 4, 7, 8):
            rgb = rgb[::-1]
        return Raster(
            np.ascontiguousarray(rgb), fmt, frame.format.name, tag, transparency
        )
    except (av.FFmpegError, ValueError, OverflowError):
        raise InvalidInputError(
            "Corrupt image or decoder pixel limit exceeded"
        ) from None


def preprocess(
    image: Raster,
    profile: Profile,
    ctx: Context,
    source_id: str = "image",
    timestamp_us: int = 0,
) -> Picture:
    report = metadata(source_id, timestamp_us)
    rgb = image.rgb
    check(rgb.ndim == 3 and rgb.shape[2] == 3 and rgb.dtype == np.uint8)
    h, w = rgb.shape[:2]
    dimensions(w, h, profile, ctx)
    gray = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    lap = (
        4 * gray[1:-1, 1:-1]
        - gray[2:, 1:-1]
        - gray[:-2, 1:-1]
        - gray[1:-1, 2:]
        - gray[1:-1, :-2]
    )
    quality = dict(
        brightness=float(gray.mean()),
        contrast=float(gray.std()),
        blur_score=float(lap.var()) if lap.size else 0.0,
        exposure_ratio=float(((gray < 0.02) | (gray > 0.98)).mean()),
        resolution_valid=True,
        corrupted=False,
        face_visible=None,
        occlusion=None,
    )
    history = [f"decode:{image.mode}->RGB"]
    if image.transparency is not None:
        history.append(f"composite:{image.transparency['background']}")
    if image.orientation != 1:
        history.append(f"orientation:{image.orientation}")
    if profile.size:
        tw, th = profile.size
        scale = min(tw / w, th / h)
        rw, rh = (
            (max(1, round(w * scale)), max(1, round(h * scale)))
            if profile.fit == "contain"
            else (tw, th)
        )
        frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
        resized = frame.reformat(
            width=rw, height=rh, format="rgb24", interpolation="BILINEAR"
        ).to_ndarray()
        x, y = (tw - rw) // 2, (th - rh) // 2
        rgb = np.zeros((th, tw, 3), dtype=np.uint8)
        rgb[y : y + rh, x : x + rw] = resized
        history.append(f"{profile.fit}:bilinear:{rw}x{rh}:pad={x},{y}:fill=0")
    pixels: NDArray[np.uint8] | NDArray[np.float32] = rgb
    if profile.color == "GRAY":
        pixels = np.rint(
            rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
        ).astype(np.uint8)[:, :, None]
    elif profile.color == "BGR":
        pixels = rgb[:, :, ::-1]
    history.append("convert:RGB->" + profile.color)
    if profile.normalize:
        pixels = pixels.astype(np.float32) / np.float32(255)
        history.append("divide:255")
    pixels = pixels.copy(order="C")
    check(bool(np.isfinite(pixels).all()))
    report.update(
        original=dict(
            width=h if image.orientation >= 5 else w,
            height=w if image.orientation >= 5 else h,
            mode=image.mode,
        ),
        width=pixels.shape[1],
        height=pixels.shape[0],
        color_space=profile.color,
        channels=pixels.shape[2],
        pixel_format=str(pixels.dtype),
        bit_depth=pixels.itemsize * 8,
        source_format=image.format or "frame",
        quality=quality,
        history=history,
    )
    ctx.guard()
    return Picture(pixels, report)


def process(
    source: Source,
    profile: Profile = Profile(),
    *,
    source_id: str = "image",
    timestamp_us: int = 0,
    context: Context | None = None,
) -> Picture:
    ctx = context or Context()
    image = decode(load(source, ctx), ctx, profile)
    return preprocess(image, profile, ctx, source_id, timestamp_us)


@dataclass(frozen=True)
class Face:
    face_id: str
    detector: str
    width: int
    height: int
    box: tuple[int, int, int, int]
    confidence: float

    def __post_init__(self) -> None:
        identifier(self.face_id)
        identifier(self.detector)
        x, y, r, b = self.box
        check(
            0 <= x < r <= self.width
            and 0 <= y < b <= self.height
            and 0 <= self.confidence <= 1
        )


@dataclass(frozen=True)
class Landmark:
    face: Face
    index: int
    x: float
    y: float
    visible: bool | None = None

    def normalized(self) -> tuple[float, float]:
        integer(self.index)
        check(0 <= self.x < self.face.width and 0 <= self.y < self.face.height)
        return self.x / self.face.width, self.y / self.face.height


class Detector(Protocol):
    def detect(self, picture: Picture, threshold: float) -> list[Face]: ...


class Landmarks(Protocol):
    def locate(self, picture: Picture, face: Face) -> list[Landmark]: ...


def detect(
    picture: Picture, provider: Detector | None = None, threshold: float = 0.5
) -> list[Face]:
    if provider is None:
        raise UnsupportedOperationError("Supply a reviewed detector")
    check(0 <= threshold <= 1)
    faces = provider.detect(picture, threshold)
    check(
        all(
            (f.height, f.width) == picture.pixels.shape[:2]
            and f.confidence >= threshold
            for f in faces
        )
    )
    return faces

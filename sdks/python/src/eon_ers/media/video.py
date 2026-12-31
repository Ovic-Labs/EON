"""Pull-based CPU video decoding. Always use Stream as a context manager."""

from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
from types import TracebackType
from typing import Any, BinaryIO, Iterator, Self

import av

from ..errors import (
    ERSError,
    InvalidInputError,
    ResourceError,
    RuntimeError,
    UnsupportedOperationError,
)
from .common import Context, File, Report, Source, check, integer, load, metadata
from .vision import Picture, Profile, Raster, dimensions, preprocess


@dataclass
class Frame:
    index: int
    timestamp_us: int
    picture: Picture


DEFAULT_PROFILE = Profile(normalize=False)


class Stream(Iterator[Frame]):
    def __init__(
        self,
        source: Source | Iterator[tuple[int, Raster]],
        *,
        profile: Profile = DEFAULT_PROFILE,
        stride: int = 1,
        max_frames: int = 36000,
        source_id: str = "video",
        context: Context | None = None,
    ) -> None:
        self.ctx = context or Context()
        self.stride = integer(stride, 1, 36000)
        self.limit = integer(max_frames, 1, 36000)
        self.profile = profile
        self.state = "initializing"
        self.container: Any = None
        self.resources = ExitStack()
        self.frames: Iterator[Any] = iter(())
        self.previous_delta: int | None = None
        self.report: Report = metadata(source_id, 0)
        self.report.update(
            source_format="frames",
            codec="raw",
            fps=None,
            frame_count=None,
            duration_us=None,
            decoded=0,
            emitted=0,
            first_us=None,
            last_us=None,
            status="partial",
            history=[f"stride:{stride}", f"limit:{max_frames}"],
            quality=dict(
                irregular=False,
                timestamps_valid=True,
                decode_errors=0,
                dropped=None,
                mean_brightness=None,
                mean_blur=None,
                resolution_valid=True,
            ),
        )
        try:
            if isinstance(source, Iterator):
                self.frames = source
            else:
                stream: BinaryIO
                if isinstance(source, File):
                    stream = self.resources.enter_context(source.open(self.ctx))
                else:
                    stream = self.resources.enter_context(
                        BytesIO(load(source, self.ctx))
                    )
                data = stream.read(12)
                stream.seek(0)
                if data.startswith(b"\x1aE\xdf\xa3"):
                    fmt = "matroska"
                elif data[4:8] == b"ftyp":
                    fmt = "mov"
                elif data[:4] == b"RIFF" and data[8:12] == b"AVI ":
                    fmt = "avi"
                else:
                    raise UnsupportedOperationError("Use Matroska, MP4 or AVI")
                self.container = av.open(
                    stream,
                    format=fmt,
                    options={"protocol_whitelist": "pipe", "err_detect": "explode"},
                )
                self.resources.callback(self.container.close)
                check(len(self.container.streams.video) > 0, "No video stream")
                track = self.container.streams.video[0]
                track.codec_context.thread_count = 1
                track.codec_context.options = {
                    "max_pixels": str(
                        min(8192**2, self.ctx.config.memory_limit_mb * 1048576 // 40)
                    ),
                    "err_detect": "explode",
                }
                self._dimensions(track.codec_context.width, track.codec_context.height)
                self.report.update(
                    source_format=fmt,
                    codec=track.codec_context.name,
                    fps=float(track.average_rate) if track.average_rate else None,
                    frame_count=track.frames or None,
                    duration_us=int(track.duration * track.time_base * 1000000)
                    if track.duration is not None
                    else None,
                )
                self.frames = iter(self.container.decode(track))
            self.state = "active"
        except Exception as exc:
            self._finish("failed")
            if isinstance(exc, ERSError):
                raise
            raise InvalidInputError("Cannot open video") from None

    def _dimensions(self, width: int, height: int) -> None:
        dimensions(width, height, self.profile, self.ctx)
        check(
            self.report.get("width", width) == width
            and self.report.get("height", height) == height,
            "Frame dimensions changed",
        )
        self.report.update(width=width, height=height)

    def __next__(self) -> Frame:
        if self.state == "paused":
            raise RuntimeError("Resume before reading")
        if self.state != "active":
            raise StopIteration
        r = self.report
        quality = r["quality"]
        try:
            while r["decoded"] < self.limit:
                self.ctx.guard()
                eof = object()
                frame: Any = next(self.frames, eof)
                if frame is eof:
                    check(r["decoded"] > 0, "Empty video")
                    if r["frame_count"] and r["decoded"] < r["frame_count"]:
                        quality["dropped"] = r["frame_count"] - r["decoded"]
                        raise InvalidInputError("Truncated video")
                    self._finish("processed")
                    raise StopIteration
                if self.container is None:
                    stamp, picture = frame
                    self._dimensions(picture.rgb.shape[1], picture.rgb.shape[0])
                else:
                    check(not frame.is_corrupt, "Corrupt frame")
                    self._dimensions(frame.width, frame.height)
                    stamp = (
                        None
                        if frame.pts is None or not frame.time_base
                        else round(frame.pts * frame.time_base * 1000000)
                    )
                if (
                    type(stamp) is not int
                    or stamp < 0
                    or (r["last_us"] is not None and stamp <= r["last_us"])
                ):
                    quality["timestamps_valid"] = False
                    raise InvalidInputError("Missing or unordered frame timestamp")
                integer(stamp)
                if r["last_us"] is not None:
                    delta = stamp - r["last_us"]
                    if self.previous_delta is not None and abs(
                        delta - self.previous_delta
                    ) > max(2, self.previous_delta * 0.05):
                        quality["irregular"] = True
                    self.previous_delta = delta
                else:
                    r["timestamp_us"] = r["first_us"] = stamp
                r["last_us"] = stamp
                index = r["decoded"]
                r["decoded"] += 1
                if index % self.stride:
                    continue
                if self.container is not None:
                    picture = Raster(
                        frame.to_ndarray(format="rgb24"), "frame", frame.format.name
                    )
                image = preprocess(
                    picture, self.profile, self.ctx, r["source_id"], stamp
                )
                r["emitted"] += 1
                for key, metric in (
                    ("mean_brightness", "brightness"),
                    ("mean_blur", "blur_score"),
                ):
                    old = quality[key] or 0
                    quality[key] = (
                        old + (image.report["quality"][metric] - old) / r["emitted"]
                    )
                if index == 0:
                    r["history"].extend(image.report["history"])
                return Frame(index, stamp, image)
            self._finish("partial")
            raise StopIteration
        except StopIteration:
            raise
        except ResourceError:
            self._finish("interrupted")
            raise
        except Exception as exc:
            quality["decode_errors"] += 1
            self._finish("failed")
            if isinstance(exc, ERSError):
                raise
            raise InvalidInputError("Frame decoding failed") from None

    def pause(self) -> None:
        if self.state != "active":
            raise RuntimeError("Stream is not active")
        self.state = "paused"

    def resume(self) -> None:
        if self.state != "paused":
            raise RuntimeError("Stream is not paused")
        self.state = "active"

    def cancel(self) -> None:
        self.ctx.cancel.set()
        self._finish("interrupted")

    def close(self) -> None:
        self._finish("partial")

    def _finish(self, status: str) -> None:
        if self.state == "closed":
            return
        self.state = "closed"
        self.report["status"] = status
        try:
            close = getattr(self.frames, "close", None)
            if close:
                close()
        finally:
            self.frames = iter(())
            self.resources.close()
            self.container = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from time import perf_counter as monotonic
from typing import Any, BinaryIO, Iterator

from .. import SCHEMA_VERSION, ERSConfig
from ..errors import InvalidInputError, ResourceError

MAX_TIME = 2**53 - 1
Report = dict[str, Any]


def check(valid: bool, message: str = "Invalid media descriptor") -> None:
    if not valid:
        raise InvalidInputError(message)


def integer(value: Any, low: int = 0, high: int = MAX_TIME) -> int:
    check(type(value) is int and low <= value <= high)
    return int(value)


def identifier(value: Any) -> str:
    check(
        isinstance(value, str)
        and re.fullmatch("[A-Za-z0-9_-]{1,128}", value) is not None
    )
    return str(value)


def metadata(source_id: str, timestamp_us: int) -> Report:
    return dict(
        schema_version=SCHEMA_VERSION,
        status="processed",
        source_id=identifier(source_id),
        timestamp_us=integer(timestamp_us),
    )


@dataclass(frozen=True)
class Context:
    """One request budget shared by its processing stages."""

    config: ERSConfig = field(default_factory=ERSConfig.resolve)
    cancel: Event = field(default_factory=Event)
    start: float = field(default_factory=monotonic, init=False)

    def guard(self, allocation: int = 0) -> None:
        if self.cancel.is_set():
            raise ResourceError("Processing cancelled")
        if (monotonic() - self.start) * 1000 >= self.config.timeout_ms:
            raise ResourceError("Processing deadline exceeded")
        if allocation > self.config.memory_limit_mb * 1048576:
            raise ResourceError("Reduce decoded buffer size")

    def size(self, n: int) -> None:
        self.guard(n)
        check(n > 0, "Empty input")
        if n > self.config.max_input_bytes:
            raise ResourceError("Reduce encoded input size")


@dataclass(frozen=True)
class File:
    """Caller-approved trusted root and untrusted portable relative name."""

    root: Path
    name: str
    mime: str | None = None

    @contextmanager
    def open(self, ctx: Context) -> Iterator[BinaryIO]:
        check(
            isinstance(self.name, str)
            and len(self.name) <= 240
            and bool(
                re.fullmatch(
                    r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*\.[A-Za-z0-9]+", self.name
                )
            ),
            "Use a portable relative filename",
        )
        try:
            root = self.root.resolve(strict=True)
            path = root
            for part in self.name.split("/"):
                check(
                    not re.fullmatch(
                        r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0]
                    )
                )
                path = path / part
                info = path.lstat()
                check(
                    not stat.S_ISLNK(info.st_mode)
                    and not (getattr(info, "st_file_attributes", 0) & 0x400),
                    "Link rejected",
                )
            check(
                stat.S_ISREG(info.st_mode)
                and path.resolve(strict=True).is_relative_to(root)
            )
            ctx.size(info.st_size)
            with path.open("rb") as stream:
                check(os.path.samestat(info, os.fstat(stream.fileno())))
                head = stream.read(16)
                stream.seek(0)
                expected = {
                    "jpg": ("image/jpeg", head.startswith(b"\xff\xd8\xff")),
                    "png": ("image/png", head.startswith(b"\x89PNG\r\n\x1a\n")),
                    "bmp": ("image/bmp", head.startswith(b"BM")),
                    "webp": (
                        "image/webp",
                        head.startswith(b"RIFF") and head[8:12] == b"WEBP",
                    ),
                    "wav": (
                        "audio/wav",
                        head.startswith((b"RIFF", b"RF64")) and head[8:12] == b"WAVE",
                    ),
                    "flac": ("audio/flac", head.startswith(b"fLaC")),
                    "mp4": ("video/mp4", head[4:8] == b"ftyp"),
                    "mov": (
                        "video/quicktime",
                        head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide"),
                    ),
                    "avi": (
                        "video/x-msvideo",
                        head.startswith(b"RIFF") and head[8:12] == b"AVI ",
                    ),
                    "mkv": ("video/x-matroska", head.startswith(b"\x1aE\xdf\xa3")),
                    "webm": ("video/webm", head.startswith(b"\x1aE\xdf\xa3")),
                }
                suffix = path.suffix[1:].lower()
                hint = expected.get({"jpeg": "jpg", "wave": "wav"}.get(suffix, suffix))
                if hint:
                    check(
                        hint[1] and self.mime in (None, hint[0]), "Media type mismatch"
                    )
                elif self.mime is not None:
                    check((self.mime, True) in expected.values(), "Media type mismatch")
                yield stream
        except FileNotFoundError:
            raise InvalidInputError("Missing media file") from None
        except OSError:
            raise InvalidInputError("Cannot read media file") from None

    def read(self, ctx: Context) -> bytes:
        with self.open(ctx) as stream:
            size = os.fstat(stream.fileno()).st_size
            ctx.size(size)
            data = stream.read(size + 1)
            check(len(data) == size)
            return data


Source = File | bytes


def load(source: Source, ctx: Context) -> bytes:
    if isinstance(source, File):
        return source.read(ctx)
    if not isinstance(source, bytes):
        raise InvalidInputError("Use immutable bytes or File")
    ctx.size(len(source))
    return source

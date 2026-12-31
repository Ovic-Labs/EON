import json
from collections import deque
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
from time import perf_counter as monotonic
from typing import Any

from ..engine.api import Inference
from ..engine.decision import Result
from ..errors import ConfigurationError, ERSError, ResourceError
from ..media.common import Context, check, identifier, integer

KINDS = ("vision", "audio", "video")
STRATEGIES = ("late", "reliability", "uncertainty", "temporal", "missing", "full")
PATH = ("RECEIVED", "VALIDATING", "PREPROCESSING", "ANALYZING", "FUSING")


@dataclass(frozen=True)
class Options:
    version: str = "1.0"
    enabled: tuple[str, ...] = KINDS
    strategy: str = "full"
    window_us: int = 2000000
    interval_ms: int = 100
    tolerance_us: int = 250000
    duration_us: int = 120000000
    frames: int = 64
    decode_limit: int = 3600
    capacity: int = 4
    quality: float = 0.2
    conflict: float = 0.5
    entropy: float = 0.95
    redact: bool = True

    def __post_init__(self) -> None:
        limits = (
            (self.window_us, 1, 60000000),
            (self.interval_ms, 1, 60000),
            (self.tolerance_us, 0, 60000000),
            (self.duration_us, 1, 3600000000),
            (self.frames, 1, 1024),
            (self.decode_limit, 1, 36000),
            (self.capacity, 1, 64),
        )
        if not (
            self.version == "1.0"
            and self.strategy in STRATEGIES
            and type(self.enabled) is tuple
            and 1 <= len(self.enabled) <= 3
            and all(k in KINDS for k in self.enabled)
            and len(set(self.enabled)) == len(self.enabled)
            and type(self.redact) is bool
            and all(type(x) is int and a <= x <= b for x, a, b in limits)
            and self.interval_ms * 1000 <= self.window_us <= self.duration_us
            and all(
                type(x) in (float, int) and 0 < x <= 1
                for x in (self.quality, self.conflict, self.entropy)
            )
        ):
            raise ConfigurationError("Invalid multimodal settings")

    def fingerprint(self, ctx: Context) -> str:
        return sha256(
            json.dumps([asdict(self), asdict(ctx.config)], sort_keys=True).encode()
        ).hexdigest()


DEFAULT = Options()
LOW_RESOURCE = Options(frames=8, capacity=1, interval_ms=500)
LOW_LATENCY = Options(frames=12, capacity=2, interval_ms=40, window_us=500000)


@dataclass(frozen=True)
class Sample:
    data: Any
    timestamp_us: int = 0
    source_id: str = "local"
    pre_cropped: bool = False
    pcm: tuple[int, int, str] | None = None


@dataclass
class Request:
    context: Context
    options: Options
    history: list[str] = field(default_factory=lambda: [PATH[0]])
    rows: dict[str, list[Result]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    latency: dict[str, float] = field(default_factory=dict)
    partial: bool = False

    def step(self, state: str) -> None:
        i = len(self.history)
        check(
            self.history == list(PATH[:i])
            and (
                state in ("FAILED", "CANCELLED")
                or (i < len(PATH) and state == PATH[i])
                or (i == len(PATH) and state in ("COMPLETED", "PARTIALLY_COMPLETED"))
            ),
            "Invalid request transition",
        )
        self.history.append(state)

    def collect(self, sdk: Inference, inputs: dict[str, Sample]) -> None:
        self.step("VALIDATING")
        ctx, o = self.context, self.options
        check(inputs.keys() <= set(KINDS))
        valid = {}
        for k, s in inputs.items():
            try:
                check(
                    k in o.enabled
                    and isinstance(s, Sample)
                    and type(s.pre_cropped) is bool
                )
                integer(s.timestamp_us)
                identifier(s.source_id)
                check(
                    s.pcm is None
                    or (k == "audio" and type(s.pcm) is tuple and len(s.pcm) == 3)
                )
                if isinstance(s.data, bytes):
                    ctx.size(len(s.data))
                self.sources[k] = k if o.redact else s.source_id
                valid[k] = s
            except ERSError as exc:
                self.errors[k] = exc.code
        self.step("PREPROCESSING")
        self.step("ANALYZING")
        for k, s in valid.items():
            t = monotonic()
            try:
                self.rows[k] = self.read(sdk, k, s)
            except ERSError as exc:
                self.errors[k] = exc.code
            except (
                ValueError,
                TypeError,
                AttributeError,
                IndexError,
                KeyError,
                OverflowError,
            ):
                self.errors[k] = "ERS_001"
            finally:
                self.latency[k] = (monotonic() - t) * 1000
            ctx.guard()
        self.step("FUSING")

    def read(self, sdk: Inference, k: str, s: Sample) -> list[Result]:
        x = s.data
        o = self.options
        self.context.guard()
        if isinstance(x, Result):
            return [x]
        if isinstance(x, (tuple, list)):
            check(
                k == "video"
                and 0 < len(x) <= o.frames
                and all(isinstance(v, Result) for v in x)
            )
            return list(x)
        if k == "vision":
            return [
                sdk.analyze_image(
                    x, pre_cropped=s.pre_cropped, timestamp_us=s.timestamp_us
                )
            ]
        if k == "audio":
            return [sdk.analyze_audio(x, pcm=s.pcm, timestamp_us=s.timestamp_us)]
        buf: deque[Result] = deque(maxlen=o.frames)

        first: int | None = None

        def sink(r: Result) -> None:
            nonlocal first
            if first is None:
                first = r.timestamp_us
            if r.timestamp_us - first > o.duration_us:
                raise ResourceError("Sequence too long")
            buf.append(
                replace(r, timestamp_us=integer(r.timestamp_us + s.timestamp_us))
            )

        info = sdk.analyze_video(
            x,
            o.interval_ms,
            max_frames=o.decode_limit,
            pre_cropped=s.pre_cropped,
            context=self.context,
            sink=sink,
        )
        self.partial = info["report"]["stream"]["status"] != "processed"
        check(bool(buf))
        return list(buf)

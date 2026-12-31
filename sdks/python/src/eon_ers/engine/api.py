"""Lazy SDK integration. No optional imports until explicitly loading a model."""

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from ..errors import InvalidInputError, ModelUnavailableError, RuntimeError

if TYPE_CHECKING:
    from ..config import ERSConfig
    from ..media.audio import Audio
    from ..media.common import Context, Source
    from ..media.video import Frame
    from ..media.vision import Picture
    from .data import Array
    from .decision import Result
    from .registry import Network


class Inference:
    _config: "ERSConfig"
    _models: dict[str, "Network"]
    _state: str

    def _ready(self) -> None:
        if self._state != "READY":
            raise RuntimeError("Initialize a fresh runtime before inference")

    def load_model(
        self, path: Path | str, sha256: str, *, experimental: bool = False
    ) -> dict[str, Any]:
        self._ready()
        from .registry import load_model

        net = load_model(Path(path), sha256, experimental=experimental)
        self._models[net.modality] = net
        return net.metadata

    def _network(self, kind: str) -> "Network":
        self._ready()
        if kind not in self._models:
            raise ModelUnavailableError("Install an approved model for this modality")
        return self._models[kind]

    def analyze_batch(
        self, kind: str, features: "Array", quality: list[float], timestamps: list[int]
    ) -> list["Result"]:
        return self._network(kind).predict(features, quality, timestamps)

    def analyze_image(
        self,
        source: "Source | str | Picture",
        *,
        pre_cropped: bool = False,
        box: tuple[int, int, int, int] | None = None,
        timestamp_us: int = 0,
    ) -> "Result":
        net = self._network("vision")
        from ..media import Context, File, vision
        from .features import visual

        ctx = Context(self._config)
        if isinstance(source, str):
            source = File(Path.cwd(), source)
        image = (
            source
            if isinstance(source, vision.Picture)
            else vision.process(
                source,
                vision.Profile(normalize=False),
                context=ctx,
                timestamp_us=timestamp_us,
            )
        )
        x, q = visual(image, net.side, ctx, box)
        if box is None and pre_cropped is not True:
            q = 0.0
        return net.predict(
            x[None, :], [q], [image.report.get("timestamp_us", timestamp_us)]
        )[0]

    def analyze_audio(
        self,
        source: "Source | str | Audio",
        *,
        pcm: tuple[int, int, str] | None = None,
        timestamp_us: int = 0,
    ) -> "Result":
        net = self._network("audio")
        from ..media import Context, File, audio
        from ..media.common import integer
        from .features import acoustic

        if isinstance(source, str):
            source = File(Path.cwd(), source)
        sound = (
            source
            if isinstance(source, audio.Audio)
            else audio.process(
                source,
                pcm=pcm,
                target_rate=16000,
                mono=True,
                timestamp_us=timestamp_us,
                context=Context(self._config),
            )
        )
        if (
            sound.report["sample_rate"] != 16000
            or sound.samples.ndim != 2
            or sound.samples.shape[1] != 1
        ):
            raise InvalidInputError("Supply a 16 kHz mono segment")
        x, q = acoustic(sound.samples[:, 0].astype(float), net.side)
        start = integer(sound.report["timestamp_us"])
        end = integer(start + len(sound.samples) * 1000000 // 16000)
        return replace(net.predict(x[None, :], [q], [start])[0], end_us=end)

    def analyze_video(
        self,
        source: "Source | str",
        frame_interval_ms: int = 500,
        *,
        max_frames: int = 36000,
        batch_size: int = 8,
        pre_cropped: bool = False,
        locate: Callable[["Frame"], tuple[int, int, int, int] | None] | None = None,
        context: "Context | None" = None,
        sink: Callable[["Result"], None] | None = None,
    ) -> dict[str, Any]:
        net = self._network("vision")
        import numpy as np

        from ..errors import ResourceError
        from ..media import Context, File
        from .video import FrameBatch, sample_frames

        if isinstance(source, str):
            source = File(Path.cwd(), source)
        ctx = context or Context(self._config)
        results: list[Result] = []

        def consume(items: list[FrameBatch]) -> None:
            predictions = net.predict(
                np.stack([r.features for r in items]),
                [r.quality for r in items],
                [r.timestamp for r in items],
            )
            for row, item in zip(predictions, items, strict=True):
                ctx.guard()
                result = replace(row, modality="video", frame_index=item.index)
                if sink:
                    sink(result)
                else:
                    if len(results) >= 4096:
                        raise ResourceError("Use a streaming sink for long videos")
                    results.append(result)

        report = sample_frames(
            source,
            net.side,
            ctx,
            consume,
            frame_interval_ms,
            max_frames,
            batch_size,
            pre_cropped,
            locate,
        )
        return dict(results=results, report=report)

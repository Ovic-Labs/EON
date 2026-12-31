from collections.abc import Callable
from dataclasses import dataclass

from ..media.common import Context, Report, Source, integer
from ..media.video import Frame, Stream
from .data import Array
from .features import visual


@dataclass
class FrameBatch:
    index: int
    timestamp: int
    features: Array
    quality: float


def sample_frames(
    source: Source,
    side: int,
    ctx: Context,
    consume: Callable[[list[FrameBatch]], None],
    interval: int,
    limit: int,
    batch_size: int,
    pre_cropped: bool,
    locate: Callable[[Frame], tuple[int, int, int, int] | None] | None = None,
) -> Report:
    integer(interval, 0, 600000)
    integer(batch_size, 1, 256)
    pending = []
    next_us = 0
    selected = 0
    with Stream(source, max_frames=limit, context=ctx) as stream:
        for frame in stream:
            if frame.timestamp_us < next_us:
                continue
            box = locate(frame) if locate else None
            x, q = visual(frame.picture, side, ctx, box)
            if box is None and not pre_cropped:
                q = 0.0
            pending.append(FrameBatch(frame.index, frame.timestamp_us, x, q))
            selected += 1
            next_us = frame.timestamp_us + 1000 * interval
            if len(pending) == batch_size:
                ctx.guard()
                consume(pending)
                pending = []
        if pending:
            ctx.guard()
            consume(pending)
        ctx.guard()
        return dict(stream=stream.report, selected=selected, interval_ms=interval)

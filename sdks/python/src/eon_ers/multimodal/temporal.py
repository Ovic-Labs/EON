from ..engine.decision import Result
from ..media.common import Report, check, integer
from .request import Options


def window(rows: list[Result], o: Options) -> tuple[list[Result], Report]:
    check(0 < len(rows) <= o.frames)
    times = [integer(r.timestamp_us) for r in rows]
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    check(
        all(d > 0 for d in gaps) and times[-1] - times[0] <= o.duration_us,
        "Duplicate, reversed or excessive sequence",
    )
    indices = [integer(r.frame_index) for r in rows if r.frame_index is not None]
    check(
        len(indices) in (0, len(rows))
        and all(a < b for a, b in zip(indices, indices[1:], strict=False))
    )
    start = next(i for i, t in enumerate(times) if t >= times[-1] - o.window_us)
    kept = rows[start:]
    period = o.interval_ms * 1000
    missing = sum(max(0, (d + period // 2) // period - 1) for d in gaps[start:])
    return kept, dict(
        first_us=times[start],
        last_us=times[-1],
        frames=len(kept),
        missing=missing,
        continuity=len(kept) / (len(kept) + missing),
        variable_rate=len(set(gaps[start:])) > 1,
    )


def variation(a: list[float], b: list[float]) -> float:
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / 2


def smooth(samples: list[list[float]], threshold: float) -> Report:
    check(bool(samples))
    delta = [variation(a, b) for a, b in zip(samples, samples[1:], strict=False)]
    return dict(
        scores=[sum(col) / len(samples) for col in zip(*samples, strict=True)],
        trend=[b - a for a, b in zip(samples[0], samples[-1], strict=True)]
        if delta
        else None,
        stability=1 - sum(delta) / len(delta) if delta else None,
        abrupt_changes=sum(d >= threshold for d in delta),
    )

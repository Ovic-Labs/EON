from ..engine.decision import Result
from ..media.common import Report, check
from .normalize import normalize
from .request import Options
from .temporal import smooth, window


def assess(k: str, rows: list[Result], o: Options) -> Report:
    check(len(rows) == 1 or k == "video")
    normalized = [normalize(r, k) for r in rows]
    kept, info = window(rows, o)
    pairs = list(zip(kept, normalized[-len(kept) :], strict=True))
    good = [
        (r, p)
        for r, p in pairs
        if p and r.input_quality >= o.quality and r.uncertainty["entropy"] <= o.entropy
    ]
    item: Report = dict(
        status="INSUFFICIENT_EVIDENCE",
        reliability=None,
        quality=sum(r.input_quality for r in kept) / len(kept),
        scores=[],
        entropy=None,
        weight=0.0,
        reason="ABSTAINED",
        evidence=[r.as_dict() for r in kept],
        used_us=[r.timestamp_us for r, p in good],
        temporal=info if k == "video" else None,
    )
    if not good:
        if any(p for r, p in pairs):
            item["reason"] = "QUALITY_OR_ENTROPY"
        return item
    summary = smooth([p for r, p in good], o.conflict)
    if k == "video":
        info.update(summary)
    q = sum(r.input_quality for r, p in good) / len(good)
    coverage = len(good) / len(kept) * info["continuity"]
    item.update(
        status="DEGRADED" if coverage < 1 or q < 0.5 else "MODEL_UNVALIDATED",
        reason=None,
        scores=summary["scores"],
        entropy=sum(r.uncertainty["entropy"] for r, p in good) / len(good),
        quality=q,
        reliability=q * coverage,
        start_us=good[0][0].timestamp_us,
        end_us=good[-1][0].end_us or good[-1][0].timestamp_us,
    )
    return item

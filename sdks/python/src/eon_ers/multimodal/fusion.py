from itertools import combinations

from ..media.common import Report
from .normalize import CATEGORIES
from .request import Options
from .temporal import variation


def weight(item: Report, strategy: str) -> float:
    value = 1.0 if strategy == "late" else float(item["reliability"])
    if strategy in ("uncertainty", "full"):
        value *= 1 - item["entropy"]
    if strategy in ("temporal", "full") and item["temporal"]:
        stability = item["temporal"]["stability"]
        if stability is not None:
            value *= stability
    return value


def combine(items: dict[str, Report], o: Options) -> Report:
    active = {k: v for k, v in items.items() if v["scores"]}
    anchor = max(
        (
            v.get("start_us", v["evidence"][-1]["timestamp_us"])
            for v in items.values()
            if v["evidence"]
        ),
        default=0,
    )
    used = {}
    for k, v in active.items():
        w = weight(v, o.strategy)
        if v["end_us"] + o.tolerance_us < anchor:
            v["reason"] = "MISALIGNED"
        elif w <= 1e-12:
            v["reason"] = "UNSTABLE"
        else:
            used[k] = w
    # Avoid counting the same vision model twice in availability-aware modes.
    if o.strategy in ("missing", "full") and {"vision", "video"} <= used.keys():
        for k in ("vision", "video"):
            used[k] /= 2
    for k, w in used.items():
        items[k]["weight"] = w / sum(used.values())
    scores = (
        [
            sum(items[k]["scores"][i] * items[k]["weight"] for k in used)
            for i in range(3)
        ]
        if used
        else []
    )
    return dict(strategy=o.strategy, used=list(used), scores=scores)


def conflict(items: dict[str, Report], used: list[str], threshold: float) -> Report:
    pairs = []
    for a, b in combinations(used, 2):
        x, y = items[a]["scores"], items[b]["scores"]
        pairs.append(
            dict(
                pair=[a, b],
                distance=variation(x, y),
                different=x.index(max(x)) != y.index(max(y)),
            )
        )
    peak = max((p["distance"] for p in pairs), default=None)
    if peak is None:
        status = (
            "UNASSESSABLE"
            if any(v["reason"] == "MISALIGNED" for v in items.values())
            else "INSUFFICIENT_INFORMATION"
        )
    elif peak >= threshold:
        status = "SIGNIFICANT_DISAGREEMENT"
    elif peak >= threshold / 2 or any(p["different"] for p in pairs):
        status = "MINOR_DISAGREEMENT"
    else:
        status = "NO_CONFLICT_DETECTED"
    return dict(status=status, distance=peak, pairs=pairs)


def interpret(
    items: dict[str, Report], fusion: Report, c: Report, o: Options
) -> Report:
    p = fusion["scores"]
    category = "INSUFFICIENT_EVIDENCE"
    if p:
        ranked = sorted(p)
        category = CATEGORIES[p.index(max(p))]
        if c["status"] == "SIGNIFICANT_DISAGREEMENT" or ranked[-1] - ranked[-2] < 0.05:
            category = "AMBIGUOUS_MULTIMODAL_EVIDENCE"
    return dict(
        category=category,
        scores=dict(zip(CATEGORIES, p, strict=False)),
        probabilities_validated=False,
    )


def uncertainty(items: dict[str, Report], c: Report) -> Report:
    sources = set()
    for v in items.values():
        if v["evidence"]:
            sources.add("MODEL_UNVALIDATED")
        if v["reason"] in ("UNAVAILABLE", "INVALID", "MODEL_UNAVAILABLE"):
            sources.add("MISSING")
        if v["reason"] == "MISALIGNED":
            sources.add("SYNCHRONIZATION")
        if v["status"] in ("DEGRADED", "INSUFFICIENT_EVIDENCE"):
            sources.add("INPUT_QUALITY_OR_ABSTENTION")
        if v["temporal"] and (
            v["temporal"]["missing"]
            or v["temporal"].get("stability") is None
            or v["temporal"].get("abrupt_changes")
        ):
            sources.add("TEMPORAL")
        if any(r["uncertainty"]["status"] == "unknown" for r in v["evidence"]):
            sources.add("POSSIBLE_SHIFT_OR_LOW_SCORE")
    if "DISAGREEMENT" in c["status"]:
        sources.add("DISAGREEMENT")
    return dict(
        sources=sorted(sources),
        increased=bool(sources - {"MODEL_UNVALIDATED"}),
        calibration="UNVALIDATED",
    )

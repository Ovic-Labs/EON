"""Pure rules for comparison, retrieval priority and evidence grouping."""

from dataclasses import dataclass
from datetime import timedelta
from math import exp, log
from typing import Any

from ..storage.ports import StorageError, require
from ..validation import EMSException, instant, utc

Data = dict[str, Any]
VERSION = "intelligence-1"
DECAY_VERSION = "half-life-1"
WINDOWS = ("immediate", "short", "session", "multi_session", "historical")
SIGNALS = (
    "session",
    "interaction",
    "episode",
    "context",
    "time",
    "category",
    "explicit",
)
FACTORS = (
    "query",
    "context",
    "time",
    "association",
    "importance",
    "recurrence",
    "coverage",
)
TYPES = ("FACIAL_EXPRESSION", "ACOUSTIC", "VIDEO_OBSERVATION", "MULTIMODAL")
FIELDS = (
    "session_id",
    "interaction_id",
    "episode_id",
    "environment",
    "application_tag",
    "context_tag",
    "context_level",
)
STATUSES = ("EXPERIMENTAL", "VALIDATED", "PRODUCTION", "UNVALIDATED")


@dataclass(frozen=True)
class Config:
    windows: tuple[int, ...] = (60, 3600, 86400, 2592000, 31536000)
    half_lives: tuple[int, ...] = (86400, 86400, 172800, 172800)
    weights: tuple[float, ...] = (2, 2, 1, 1, 1, 1, 1)
    association_weights: tuple[float, ...] = (1, 1, 2, 2, 1, 1, 2)
    context_fields: tuple[str, ...] = FIELDS
    proximity: int = 120
    gap: int = 600
    skew: int = 2
    minimum: int = 3
    sessions: int = 2
    allow_uncertain: bool = False
    stages: tuple[str, ...] = ("VALIDATED",)
    cap: int = 128
    timeout_ms: int = 5000

    def __post_init__(self) -> None:
        for items, size in [
            (self.weights, 7),
            (self.association_weights, 7),
            (self.windows, 5),
            (self.half_lives, 4),
        ]:
            require(type(items) is tuple and len(items) == size)
        for items in (self.weights, self.association_weights):
            require(
                all(type(n) in (float, int) and 0 <= n <= 1000 for n in items)
                and sum(items) > 0
            )
        for x in (*self.windows, *self.half_lives, self.gap, self.proximity):
            require(type(x) is int and 1 <= x <= 315576000)
        for x, lo, hi in [
            (self.cap, 2, 256),
            (self.timeout_ms, 1, 30000),
            (self.minimum, 2, self.cap),
            (self.sessions, 2, 16),
            (self.skew, 0, 86400),
        ]:
            require(type(x) is int and lo <= x <= hi)
        for keys, allowed in [(self.context_fields, FIELDS), (self.stages, STATUSES)]:
            require(
                type(keys) is tuple
                and keys
                and all(x in allowed for x in keys)
                and len(set(keys)) == len(keys)
            )
        require(type(self.allow_uncertain) is bool)

    def seconds(self, name: str) -> int:
        require(name in WINDOWS)
        return self.windows[WINDOWS.index(name)]


def stamp(x: Any) -> str:
    try:
        require(type(x) is str and len(x) <= 40, "INVALID_TIME")
        return utc(instant(x))
    except (EMSException, ValueError, OverflowError):
        raise StorageError("INVALID_TIME") from None


def shifted(at: str, seconds: int) -> str:
    try:
        return utc(instant(at) + timedelta(seconds=seconds))
    except OverflowError:
        raise StorageError("INVALID_TIME") from None


def delta(first: str, last: str) -> float:
    return (instant(last) - instant(first)).total_seconds()


def compare(
    first: str | None,
    second: str | None,
    *,
    first_end: str | None = None,
    second_end: str | None = None,
    window: int = 0,
    skew: int = 0,
) -> Data:
    require(all(type(x) is int and 0 <= x <= 315576000 for x in (window, skew)))
    if first is None or second is None:
        return dict(relationship="UNKNOWN", ordering_uncertain=True, seconds=None)
    a, b = stamp(first), stamp(second)
    x = stamp(first_end) if first_end is not None else a
    y = stamp(second_end) if second_end is not None else b
    require(a <= x and b <= y, "INVALID_TIME")
    dt = delta(a, b)
    relation = (
        "SAME_TIMESTAMP"
        if a == b
        else "OVERLAPS"
        if x >= b and y >= a
        else "BEFORE"
        if a < b
        else "AFTER"
    )
    near = abs(dt) <= window
    return dict(
        relationship=relation,
        seconds=dt,
        ordering_uncertain=relation in ("SAME_TIMESTAMP", "OVERLAPS")
        or abs(dt) <= skew,
        proximity="WITHIN_WINDOW" if near else None,
    )


def context(m: Data) -> Data:
    base = m["evidence"]["context"]
    return dict(
        session_id=m["session_id"],
        interaction_id=m["interaction_id"],
        episode_id=m["episode_ids"] or None,
        environment=base["environment"],
        application_tag=base["application_tag"],
        context_tag=m["context_tag"],
        context_level=m["context_level"],
    )


def contextual(
    m: Data, target: Data, cfg: Config, *, pair_session: str | None = None
) -> Data:
    require(type(target) is dict and set(target) <= set(cfg.context_fields))
    actual = context(m)
    matched: list[str] = []
    missing = []
    unmatched: list[str] = []
    for k, v in target.items():
        left = actual[k]
        if v is None or left is None:
            missing.append(k)
            continue
        if k == "episode_id":
            values = v if isinstance(v, list) else [v]
            require(all(type(x) is str and len(x) <= 128 for x in values))
            equal = bool(set(left) & set(values))
        else:
            require(type(v) is str and 0 < len(v) <= 128)
            equal = left == v
            session = (
                pair_session if pair_session is not None else target.get("session_id")
            )
            if k == "interaction_id" and session is not None:
                equal = equal and actual["session_id"] == session
        (matched if equal else unmatched).append(k)
    n = len(matched) + len(unmatched)
    return dict(
        score=len(matched) / n if n else None,
        matched=sorted(matched),
        unmatched=sorted(unmatched),
        missing=sorted(missing),
        incomplete=bool(missing) or not n,
        algorithm_version=VERSION,
        explanation="Equal comparable fields divided by comparable fields",
        evidence_reference=m["evidence_reference"],
        context_version=m["context_version"],
    )


def weighted(names: tuple[str, ...], values: Data, weights: tuple[float, ...]) -> Data:
    factors = dict(zip(names, weights, strict=True))
    denom = sum(w for k, w in factors.items() if values[k] is not None)
    terms = {
        k: w * values[k] / denom if denom and values[k] is not None else None
        for k, w in factors.items()
    }
    return dict(
        score=round(sum(x for x in terms.values() if x is not None), 10)
        if denom
        else None,
        features=values,
        weights=factors,
        contributions=terms,
        missing=[k for k in names if values[k] is None],
        algorithm_version=VERSION,
    )


def signals(a: Data, b: Data, cfg: Config) -> Data:
    require(a["memory_id"] != b["memory_id"], "INVALID_RELATION")
    detail = contextual(
        a,
        {k: v for k, v in context(b).items() if k in cfg.context_fields},
        cfg,
        pair_session=b["session_id"],
    )
    dt = compare(
        a["observation_timestamp"],
        b["observation_timestamp"],
        window=cfg.proximity,
        skew=cfg.skew,
    )
    fields = set(detail["matched"])
    common = fields & {"application_tag", "context_tag"}
    if "context_level" not in fields:
        common.discard("context_tag")
    comparable = set(cfg.context_fields) - set(detail["missing"])
    shared = (
        int(bool(common))
        if "application_tag" in comparable
        or {"context_tag", "context_level"} <= comparable
        else None
    )
    links = [x for x in a["_links"] if x["target"] == b["memory_id"]]
    vals = dict(
        session=int(a["session_id"] == b["session_id"]),
        interaction=int(
            (a["session_id"], a["interaction_id"])
            == (b["session_id"], b["interaction_id"])
        ),
        episode=int("episode_id" in fields)
        if a["episode_ids"] and b["episode_ids"]
        else None,
        context=shared,
        time=int(bool(dt["proximity"])),
        category=int(a["observation_category"] == b["observation_category"]),
        explicit=int(bool(links)) if links else None,
    )
    for k, f in (
        ("session", "session_id"),
        ("interaction", "interaction_id"),
        ("episode", "episode_id"),
    ):
        if f not in cfg.context_fields:
            vals[k] = None
    if not {"application_tag", "context_tag"} & set(cfg.context_fields):
        vals["context"] = None
    return dict(
        source=a["memory_id"],
        target=b["memory_id"],
        types=[k for k, v in vals.items() if v],
        context=detail,
        temporal=dt,
        explicit=links,
        **weighted(SIGNALS, vals, cfg.association_weights),
    )


def decay(m: Data, at: str, cfg: Config) -> Data:
    ref = m.get("observation_timestamp")
    half = cfg.half_lives[TYPES.index(m["observation_type"])]
    seconds = delta(stamp(ref), stamp(at)) if ref is not None else None
    return dict(
        factor=exp(-log(2) * seconds / half)
        if seconds is not None and seconds >= 0
        else None,
        elapsed_seconds=seconds,
        half_life_seconds=half,
        reference=ref,
        calculated_at=at,
        algorithm_version=DECAY_VERSION,
        reason="MISSING_TIME"
        if seconds is None
        else "FUTURE_REFERENCE"
        if seconds < 0
        else "OCCURRENCE_AGE",
    )


def evidence(m: Data) -> Data:
    return dict(
        memory_id=m["memory_id"],
        version=m["version"],
        source_event_id=m["source_event_id"],
        session_id=m["session_id"],
        interaction_id=m["interaction_id"],
        episode_ids=m["episode_ids"],
        occurred=m["observation_timestamp"],
        category=m["observation_category"],
        modalities=m["source_modality"],
        calibration=m["evidence"]["calibration"],
        evidence_reference=m["evidence_reference"],
        uncertainty=m["evidence"]["disposition"],
        qualifications=sorted(
            {
                o["qualification"]
                for o in m["evidence"]["observations"]
                if o["category"] and o["qualification"]
            }
        ),
        context_version=m["context_version"],
    )

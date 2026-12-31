"""On-demand refresh of bounded pattern definitions using current authorized evidence."""

from collections import Counter

from ..storage.ports import require
from .rules import VERSION, Data, evidence, shifted, stamp
from .snapshot import Snapshot

KINDS = ("category", "window", "sessions", "context", "sequence")


def candidates(
    s: Snapshot, definition: Data, prior: Data | None
) -> tuple[list[Data], Data]:
    cfg = s.cfg
    kind = definition["pattern_type"]
    seq = definition["categories"]
    count = definition["minimum"]
    as_of = definition["end"] or s.t
    lo = shifted(as_of, -cfg.seconds(definition["window"]))
    if definition["start"]:
        lo = max(lo, definition["start"])
    args: Data = dict(start=lo, end=as_of, active_only=True)
    if kind != "sequence":
        args["category"] = seq[0]
    if kind == "context":
        args["authorized_context"] = definition["authorized_context"]
    rows = s.select(**args)
    s.count("pattern_candidates", len(rows))

    # Reuse only proven positive qualifications, after fresh scope, retention,
    # temporal, context and authenticated source checks in this transaction.
    previous = {}
    if (
        prior
        and prior["qualification"] == "QUALIFIED"
        and prior["policy"]["stages"] == list(cfg.stages)
        and prior["policy"]["allow_uncertain"] == cfg.allow_uncertain
        and prior["algorithm_version"] == VERSION
    ):
        previous = {r["memory_id"]: r for r in prior["evidence"]}

    def eligible(m: Data) -> bool:
        if previous.get(m["memory_id"]) == evidence(m):
            s.count("qualifications_reused")
            return True
        s.count("qualifications_evaluated")
        e = m["evidence"]
        obs = [o for o in e["observations"] if o["modality"] in m["source_modality"]]
        return bool(
            obs
            and e["schema_version"] == "1.0.0"
            and m["memory_schema_version"] == "1.0.0"
            and e["status"] == "SUCCESS"
            and (
                e["disposition"] == "OBSERVED"
                or (cfg.allow_uncertain and e["disposition"] == "UNCERTAIN")
            )
            and all(
                o["qualification"] in cfg.stages
                and o["category"]
                and not o["abstained"]
                and o["scores"]
                for o in obs
            )
        )

    hits = []
    if kind == "sequence":
        # Contiguous non-overlapping runs within each authorized interaction.
        groups: dict[tuple[str, str], list[Data]] = {}
        for m in rows:
            groups.setdefault((m["session_id"], m["interaction_id"]), []).append(m)
        for group in groups.values():
            # A tie across two candidate runs is just as ambiguous as one inside a run.
            times = Counter(x["observation_timestamp"] for x in group)
            i = 0
            while i + len(seq) <= len(group):
                chunk = group[i : i + len(seq)]
                if (
                    [x["observation_category"] for x in chunk] == seq
                    and all(eligible(x) for x in chunk)
                    and all(times[x["observation_timestamp"]] == 1 for x in chunk)
                ):
                    hits.extend(chunk)
                    i += len(seq)
                else:
                    i += 1
        hits.sort(key=lambda x: (x["observation_timestamp"], x["evidence_reference"]))
    else:
        hits = [m for m in rows if eligible(m)]
    sessions = sorted({m["session_id"] for m in hits})
    occurrences = len(hits) // len(seq)
    qualified = (
        len(hits) >= count
        and (kind != "sessions" or len(sessions) >= cfg.sessions)
        and (kind != "sequence" or occurrences >= 2)
    )
    flags = sorted({m["evidence"]["disposition"] for m in hits})
    data = dict(
        definition=definition,
        pattern_type=kind,
        categories=seq,
        observation_count=len(hits),
        occurrences=occurrences,
        session_ids=sessions,
        episode_ids=sorted({ep for m in hits for ep in m["episode_ids"]}),
        qualification="QUALIFIED" if qualified else "BELOW_THRESHOLD",
        first_observed=hits[0]["observation_timestamp"] if hits else None,
        last_observed=hits[-1]["observation_timestamp"] if hits else None,
        evaluated_window=[lo, as_of],
        detected_at=s.t,
        algorithm_version=VERSION,
        uncertainty=flags,
        evidence_completeness={
            "considered": len(rows),
            "qualifying": len(hits),
            "unrecorded": "UNKNOWN",
        },
        policy=dict(
            allow_uncertain=cfg.allow_uncertain,
            stages=list(cfg.stages),
            schema="1.0.0",
            sessions=cfg.sessions,
            seconds=cfg.seconds(definition["window"]),
        ),
        limitations=["RECORDED_OBSERVATIONS_ONLY", "NO_CAUSAL_OR_IDENTITY_INFERENCE"],
    )
    return hits, data


def refresh(s: Snapshot, definition: Data, prior: Data | None, write: bool) -> Data:
    hits, data = candidates(s, definition, prior)
    qualified = data["qualification"] == "QUALIFIED"
    if qualified:
        s.count("qualified_patterns")
    if not prior and not qualified:
        return dict(data, pattern_id=None, memory_ids=[], evidence=[])
    if prior:
        s.count("pattern_recalculations")
    # Ignore wall-clock drift for unchanged membership. A rolling window is
    # evaluated on every call and the actual detection interval is kept.
    fingerprint = s.v.token(
        "qualification",
        definition,
        data["policy"],
        data["evidence_completeness"],
        data["qualification"],
        [evidence(m) for m in hits],
    )
    if prior and fingerprint == prior["snapshot"]:
        return prior
    if not write:
        return dict(
            data,
            qualification="STALE",
            pattern_id=prior["id"] if prior else None,
            memory_ids=[],
            evidence=[],
        )
    data["snapshot"] = fingerprint
    data["status"] = "ACTIVE" if qualified else "INVALIDATED"
    # A lost threshold has no new positive evidence. Previous dependencies
    # still govern erasure of every revision.
    return s.save("pattern", definition, data, hits, prior)


def detect_observation_patterns(
    s: Snapshot,
    pattern_type: str,
    category: str | None = None,
    sequence: list[str] | None = None,
    minimum: int | None = None,
    window: str = "historical",
    start: str | None = None,
    end: str | None = None,
    authorized_context: Data | None = None,
) -> Data:
    s.write()
    require(pattern_type in KINDS)
    categories = (
        (sequence if sequence is not None else [])
        if pattern_type == "sequence"
        else [category]
    )
    require(
        type(categories) is list
        and 1 <= len(categories) <= 8
        and all(type(x) is str and 0 < len(x) <= 128 for x in categories)
    )
    if pattern_type == "sequence":
        require(len(categories) >= 2 and category is None)
    else:
        require(sequence is None)
    require(
        (pattern_type == "context") == bool(authorized_context)
        and (authorized_context is None or type(authorized_context) is dict)
    )
    count = s.cfg.minimum if minimum is None else minimum
    require(type(count) is int and 2 <= count <= s.cfg.cap)
    definition = dict(
        pattern_type=pattern_type,
        categories=categories,
        minimum=count,
        window=window,
        start=stamp(start) if start is not None else None,
        end=stamp(end) if end is not None else None,
        authorized_context=authorized_context,
    )
    old = s.lookup("pattern", definition)
    return refresh(s, definition, s.load(old, "pattern") if old else None, True)


def get_pattern_evidence(s: Snapshot, pattern_id: str) -> Data:
    old = s.load(pattern_id, "pattern")
    return refresh(s, old["definition"], old, False)


def recalculate_pattern(s: Snapshot, pattern_id: str) -> Data:
    s.write()
    old = s.load(pattern_id, "pattern")
    return refresh(s, old["definition"], old, True)


def get_detected_patterns(
    s: Snapshot, limit: int = 10, after: str | None = None
) -> Data:
    page = s.page("pattern", limit, after)
    page["items"] = [
        r
        for old in page["items"]
        if (r := refresh(s, old["definition"], old, False))["qualification"]
        == "QUALIFIED"
    ]
    return page


analyze_temporal_patterns = detect_observation_patterns

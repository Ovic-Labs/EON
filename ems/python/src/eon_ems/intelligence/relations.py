"""Explicit and derived relationships, non-destructive adjudication and grouping."""

from typing import Any

from ..storage.ports import require
from ..storage.retention import bounded
from .rules import Data, context, contextual, delta, evidence, signals
from .snapshot import Snapshot


def compare_memory_context(s: Snapshot, source: str, target: str) -> Data:
    s.count("context_comparisons")
    left, right = s.get(source), s.get(target)
    return dict(
        signals(left, right, s.cfg)["context"],
        references=[evidence(left), evidence(right)],
    )


def calculate_context_relevance(s: Snapshot, memory_id: str, criteria: Data) -> Data:
    s.count("context_comparisons")
    require(
        type(criteria) is dict
        and criteria
        and all(type(v) is str and 0 < len(v) <= 128 for v in criteria.values())
    )
    return contextual(s.get(memory_id), criteria, s.cfg)


def find_association_candidates(
    s: Snapshot, source: str, limit: int = 20, after: str | None = None, **filters: Any
) -> Data:
    bounded(limit)
    m = s.get(source)
    require(m["memory_status"] == "ACTIVE", "INELIGIBLE_SOURCE")
    require(
        set(filters)
        <= {
            "start",
            "end",
            "category",
            "modality",
            "episode_id",
            "authorized_context",
            "session_id",
            "interaction_id",
        }
    )
    rows = s.select(**filters, active_only=True, after=after, take=limit + 1)
    found = []
    for other in rows[:limit]:
        if other["memory_id"] == source:
            continue
        x = signals(m, other, s.cfg)
        if x["types"]:
            found.append(
                dict(
                    x,
                    status="CANDIDATE",
                    evidence=[evidence(m), evidence(other)],
                    created_at=s.t,
                    materialized=False,
                    association_id=s.v.token(
                        "candidate", s.partition, evidence(m), evidence(other), x
                    )[:32],
                )
            )
    last = rows[limit - 1] if len(rows) > limit else None
    return dict(
        items=found,
        next_cursor=last["observation_timestamp"] + "|" + last["evidence_reference"]
        if last
        else None,
    )


get_contextual_associations = find_association_candidates


def create_memory_association(s: Snapshot, source: str, target: str) -> Data:
    s.write()
    a, b = s.get(source), s.get(target)
    require(a["memory_status"] == b["memory_status"] == "ACTIVE", "INELIGIBLE_SOURCE")
    sig = signals(a, b, s.cfg)
    require(sig["types"], "NO_SUPPORT")
    s.count("associations_created")
    return s.save(
        "association",
        [source, target, evidence(a), evidence(b)],
        dict(
            sig,
            status="CANDIDATE",
            materialized=True,
            proximity_seconds=s.cfg.proximity,
            skew_seconds=s.cfg.skew,
            context_fields=list(s.cfg.context_fields),
        ),
        [a, b],
    )


def visible(s: Snapshot, r: Data) -> Data:
    if not s.current(r):
        return dict(r, status="INVALIDATED", reason="SOURCE_CHANGED")
    return r


def get_memory_associations(
    s: Snapshot, memory_id: str, limit: int = 20, after: str | None = None
) -> Data:
    page = s.page("association", limit, after, memory_id)
    page["items"] = [visible(s, r) for r in page["items"]]
    return page


def update_association_status(
    s: Snapshot, association_id: str, expected: int, status: str
) -> Data:
    s.write()
    old = s.load(association_id, "association")
    require(type(expected) is int and old["version"] == expected, "VERSION_CONFLICT")
    transitions = {
        "CANDIDATE": ("ACTIVE", "REJECTED", "INVALIDATED"),
        "ACTIVE": ("SUPERSEDED", "INVALIDATED"),
    }
    require(status in transitions.get(old["status"], ()), "INVALID_TRANSITION")
    require(status == "INVALIDATED" or s.current(old), "STALE_EVIDENCE")
    if status == "REJECTED":
        s.count("associations_rejected")
    return s.save("association", None, dict(old, status=status), s.sources(old), old)


def conflicts(a: Data, b: Data, skew: int) -> list[str]:
    out = []
    x, y = a["evidence"], b["evidence"]
    same = a["session_id"] == b["session_id"]
    interaction = same and a["interaction_id"] == b["interaction_id"]
    if a["source_event_id"] == b["source_event_id"]:
        out.append(
            "DUPLICATE_SOURCE"
            if x["provenance"] == y["provenance"]
            else "SOURCE_METADATA"
        )
    if (
        a["memory_schema_version"] != b["memory_schema_version"]
        or x["provenance"]["source_schema"] != y["provenance"]["source_schema"]
    ):
        out.append("SCHEMA_VERSION")
    if not interaction and set(a["episode_ids"]) & set(b["episode_ids"]):
        out.append("INCOMPATIBLE_EPISODE")
    if same and any(
        x["temporal"][k] != y["temporal"][k] for k in ("session_start", "session_end")
    ):
        out.append("SESSION_BOUNDS")
    if interaction:
        diff = delta(a["observation_timestamp"], b["observation_timestamp"])
        order = y["context"]["sequence"] - x["context"]["sequence"]
        if diff * order < 0 or (not order and abs(diff) > skew):
            out.append("SEQUENCE_TIMESTAMP")
        if (
            abs(diff) <= skew
            and x["provenance"]["input_sha256"] == y["provenance"]["input_sha256"]
        ):
            out.append("POSSIBLE_DUPLICATE")
        if abs(diff) <= skew and a["observation_category"] != b["observation_category"]:
            out.append("SIMULTANEOUS_DIFFERENCE")
    if (
        same
        and a["context_level"] == b["context_level"]
        and (interaction or a["context_level"] == "SESSION")
        and a["context_tag"]
        and b["context_tag"]
        and a["context_tag"] != b["context_tag"]
    ):
        out.append("CONTEXT_MISMATCH")
    if any(
        link["kind"] == "CONTRADICTS" and link["target"] == v["memory_id"]
        for u, v in ((a, b), (b, a))
        for link in u["_links"]
    ):
        out.append("EXPLICIT_CONTRADICTION")
    return out


def detect_memory_conflicts(
    s: Snapshot, source: str, target: str, expected: int | None = None
) -> Data:
    s.write()
    a, b = s.get(source), s.get(target)
    require(source != target, "INVALID_RELATION")
    reasons = conflicts(a, b, s.cfg.skew)
    if expected is not None:
        require(type(expected) is int and expected >= 1)
        if expected != a["version"]:
            reasons.append("CONCURRENT_UPDATE")
    s.count("conflict_detections")
    items = []
    for reason in reasons:
        key = [reason, source, target, a["version"], b["version"], expected]
        old = s.lookup("conflict", key)
        items.append(
            s.load(old, "conflict")
            if old
            else s.save(
                "conflict",
                key,
                dict(
                    status="UNRESOLVED",
                    reason=reason,
                    expected=expected,
                    detected_at=s.t,
                    sequences=[m["evidence"]["context"]["sequence"] for m in (a, b)],
                    contexts=[context(a), context(b)],
                ),
                [a, b],
            )
        )
    s.count("unresolved_conflicts", sum(r["status"] == "UNRESOLVED" for r in items))
    return dict(items=items)


def get_memory_conflicts(
    s: Snapshot, memory_id: str, limit: int = 20, after: str | None = None
) -> Data:
    return s.page("conflict", limit, after, memory_id)


def resolve_memory_conflict(
    s: Snapshot,
    conflict_id: str,
    expected: int,
    status: str,
    reference: str | None = None,
) -> Data:
    s.write()
    old = s.load(conflict_id, "conflict")
    require(type(expected) is int and expected == old["version"], "VERSION_CONFLICT")
    require(
        status
        in (
            "UNRESOLVED",
            "MANUAL_REVIEW",
            "SOURCE_EVIDENCE",
            "METADATA_CORRECTION",
            "MARKED_DUPLICATE",
            "INVALIDATED",
        )
        and status != old["status"],
        "INVALID_TRANSITION",
    )
    sources = s.sources(old)
    if status == "SOURCE_EVIDENCE":
        require(
            reference in [m["source_event_id"] for m in sources], "MISSING_EVIDENCE"
        )
    elif status == "METADATA_CORRECTION":
        require(
            old["reason"] in ("CONTEXT_MISMATCH", "CONCURRENT_UPDATE")
            and old["reason"] not in conflicts(sources[0], sources[1], s.cfg.skew),
            "MISSING_CORRECTION",
        )
        require(
            any(
                m["memory_id"] == reference
                and m["version"] > prior["version"]
                and m["action"] in ("CONTEXT_UPDATED", "METADATA_UPDATED")
                for m, prior in zip(sources, old["evidence"], strict=True)
            ),
            "MISSING_CORRECTION",
        )
    elif status == "MARKED_DUPLICATE":
        require(
            old["reason"] in ("POSSIBLE_DUPLICATE", "DUPLICATE_SOURCE")
            and reference is None,
            "INVALID_RESOLUTION",
        )
    else:
        require(reference is None)
    return s.save(
        "conflict",
        None,
        dict(old, status=status, resolution_reference=reference, resolved_at=s.t),
        sources,
        old,
    )


def find_consolidation_candidates(s: Snapshot, memory_ids: list[str]) -> Data:
    s.write()
    require(type(memory_ids) is list and 2 <= len(memory_ids) <= 32)
    records = [s.get(i) for i in memory_ids]
    require(
        len(set(memory_ids)) == len(records)
        and all(m["memory_status"] == "ACTIVE" for m in records)
    )
    records.sort(key=lambda m: (m["observation_timestamp"], m["evidence_reference"]))
    common = set.intersection(*(set(m["episode_ids"]) for m in records))
    groups = []
    if common:
        groups.append("RELATED_EPISODE")
    if len({m["observation_category"] for m in records}) == 1:
        groups.append("REPEATED_CATEGORY")
    if (
        len({(m["context_level"], m["context_tag"]) for m in records}) == 1
        and records[0]["context_tag"]
    ):
        groups.append("SHARED_CONTEXT")
    if len({(m["session_id"], m["interaction_id"]) for m in records}) == 1:
        groups.append("EPISODE_SUGGESTION")
    pairs = [
        conflicts(a, b, s.cfg.skew) for a, b in zip(records, records[1:], strict=False)
    ]
    if any("POSSIBLE_DUPLICATE" in p for p in pairs):
        groups.append("CHECK_DUPLICATE")
    s.count("consolidation_candidates", len(groups))
    if not groups:
        return dict(items=[])
    key = [evidence(m) for m in records]
    existing = s.lookup("consolidation", key)
    if existing:
        return dict(items=[s.load(existing, "consolidation")])
    s.count("consolidation_operations")
    return dict(
        items=[
            s.save(
                "consolidation",
                key,
                dict(
                    types=groups,
                    status="CANDIDATE",
                    shared_episodes=sorted(common),
                    adjacent_conflicts=pairs,
                    limitations=["SUGGESTION_ONLY", "SOURCES_UNCHANGED"],
                ),
                records,
            )
        ]
    )


def get_consolidation_history(
    s: Snapshot, memory_id: str, limit: int = 20, after: str | None = None
) -> Data:
    page = s.page("consolidation", limit, after, memory_id)
    page["items"] = [visible(s, r) for r in page["items"]]
    return page


def history(
    s: Snapshot, kind: str, item_id: str, after: int = 0, limit: int = 10
) -> Data:
    require(
        kind in ("pattern", "conflict", "association", "consolidation")
        and type(after) is int
        and after >= 0
    )
    bounded(limit)
    item = s.load(item_id, kind)
    end = min(after + limit, item["version"])
    return dict(
        historical=True,
        items=[s.load(item_id, kind, n) for n in range(after + 1, end + 1)],
        next_cursor=end if end < item["version"] else None,
    )

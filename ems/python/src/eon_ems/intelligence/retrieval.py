"""Reconstruction, decay and ranking are pure views of a transaction snapshot."""

from typing import Any

from ..storage.ports import require
from ..storage.retention import bounded, identifier
from .patterns import get_pattern_evidence
from .relations import conflicts
from .rules import (
    FACTORS,
    VERSION,
    Data,
    compare,
    context,
    contextual,
    decay,
    delta,
    evidence,
    shifted,
    signals,
    stamp,
    weighted,
)
from .snapshot import Snapshot

FILTERS = {
    "start",
    "end",
    "session_id",
    "interaction_id",
    "episode_id",
    "category",
    "modality",
    "authorized_context",
    "active_only",
}


def compare_memory_timestamps(s: Snapshot, source: str, target: str) -> Data:
    s.count("temporal_queries")
    a, b = s.get(source), s.get(target)
    return compare(
        a["observation_timestamp"],
        b["observation_timestamp"],
        window=s.cfg.proximity,
        skew=s.cfg.skew,
    )


get_temporal_relationship = compare_memory_timestamps


def get_memories_by_time_window(
    s: Snapshot, window: str = "short", at: str | None = None, **filters: Any
) -> Data:
    require(not {"start", "end"} & set(filters))
    return reconstruct_context(s, **s.window(window, at), **filters)


def reconstruct_context(
    s: Snapshot,
    *,
    around: str | None = None,
    source_event_id: str | None = None,
    window: str = "immediate",
    limit: int = 25,
    after: str | None = None,
    **filters: Any,
) -> Data:
    s.count("temporal_queries")
    s.count("reconstructions")
    bounded(limit)
    require(set(filters) <= FILTERS and not (around and source_event_id))
    if source_event_id is not None:
        row = s.c.execute(
            "SELECT m.id FROM source_refs r JOIN memories m ON m.event=r.event WHERE source=?",
            (s.v.token("ERS", identifier(source_event_id)),),
        ).fetchone()
        require(row, "NOT_FOUND")
        around = row[0]
    if around is not None:
        require(not {"start", "end"} & set(filters))
        anchor = s.get(around)["observation_timestamp"]
        sec = s.cfg.seconds(window)
        filters.update(start=shifted(anchor, -sec), end=shifted(anchor, sec))
    rows = s.select(**filters, take=limit + 1, after=after)
    tail = rows[limit - 1] if len(rows) > limit else None
    rows = rows[:limit]
    facts = []
    derived = []
    missing = []
    gaps = []
    issues = []
    for m in rows:
        e = m["evidence"]
        times = e["temporal"]
        ctx = context(m)
        delay = delta(times["occurred_at"], times["ingested_at"])
        absent = [k for k, v in ctx.items() if v is None] + [
            k for k, v in times.items() if v is None
        ]
        if absent:
            missing.append(dict(memory_id=m["memory_id"], fields=absent))
        facts.append(
            dict(
                **evidence(m),
                context=ctx,
                context_source=m["evidence_reference"],
                original_timestamp=m["original_timestamp"],
                times=times,
                ingestion_delay_seconds=delay,
                delayed=delay > s.cfg.gap,
                created=m["created_at"],
                updated=m["updated_at"],
                expires=m["expires_at"],
                sequence=e["context"]["sequence"],
                provenance=e["provenance"],
                status=m["memory_status"],
            )
        )
    for a, b in zip(rows, rows[1:], strict=False):
        pair = signals(a, b, s.cfg)
        derived.append(pair)
        reasons = conflicts(a, b, s.cfg.skew)
        if reasons:
            issues.append(
                dict(source=a["memory_id"], target=b["memory_id"], reasons=reasons)
            )
        dt = pair["temporal"]["seconds"]
        if (a["session_id"], a["interaction_id"]) == (
            b["session_id"],
            b["interaction_id"],
        ):
            jump = (
                b["evidence"]["context"]["sequence"]
                - a["evidence"]["context"]["sequence"]
            )
            pair["sequence_delta"] = jump
            if jump > 1:
                missing.append(
                    dict(
                        source=a["memory_id"],
                        target=b["memory_id"],
                        sequence_gap=jump - 1,
                        reason="NO_VISIBLE_RECORDS_FOR_INTERVENING_SEQUENCE",
                    )
                )
        pair["ingestion_delta_seconds"] = delta(
            a["evidence"]["temporal"]["ingested_at"],
            b["evidence"]["temporal"]["ingested_at"],
        )
        if dt > s.cfg.gap:
            gaps.append(dict(source=a["memory_id"], target=b["memory_id"], seconds=dt))
    return dict(
        reconstruction_id=s.v.token(
            "reconstruct", s.partition, filters, [evidence(x) for x in rows]
        )[:32],
        algorithm_version=VERSION,
        scope=dict(filters, around=around),
        records=facts,
        derived=derived,
        missing=missing,
        conflicts=issues,
        gaps=gaps,
        ordering_uncertain=any(x["temporal"]["ordering_uncertain"] for x in derived),
        next_cursor=tail["observation_timestamp"] + "|" + tail["evidence_reference"]
        if tail
        else None,
        limitations=[
            "ADJACENT_VISIBLE_RECORDS_ONLY",
            "GAPS_ARE_UNKNOWN",
            "NO_INFERRED_CONTINUITY",
        ],
    )


reconstruct_event_sequence = reconstruct_context


def evaluate_memory_decay(s: Snapshot, memory_id: str, at: str | None = None) -> Data:
    s.count("decay_calculations")
    return decay(s.get(memory_id), stamp(at) if at is not None else s.t, s.cfg)


def rank_relevant_memories(
    s: Snapshot,
    *,
    at: str | None = None,
    criteria: Data | None = None,
    query_category: str | None = None,
    association_id: str | None = None,
    pattern_id: str | None = None,
    memory_id: str | None = None,
    offset: int = 0,
    limit: int = 25,
    **filters: Any,
) -> Data:
    s.count("ranking_requests")
    bounded(limit)
    require(
        set(filters) <= FILTERS and type(offset) is int and 0 <= offset <= s.cfg.cap
    )
    require(
        query_category is None
        or (type(query_category) is str and 0 < len(query_category) <= 128)
    )
    require(
        criteria is None
        or (
            type(criteria) is dict
            and criteria
            and set(criteria) <= set(s.cfg.context_fields)
            and all(type(v) is str and 0 < len(v) <= 128 for v in criteria.values())
        )
    )
    now = stamp(at) if at is not None else s.t
    restrict = None
    link = None
    pattern = None
    if association_id is not None:
        link = s.load(association_id, "association")
        require(link["status"] == "ACTIVE" and s.current(link), "STALE_EVIDENCE")
        restrict = set(link["memory_ids"])
    if pattern_id is not None:
        pattern = get_pattern_evidence(s, pattern_id)
        require(pattern["qualification"] == "QUALIFIED", "STALE_EVIDENCE")
        ids = set(pattern["memory_ids"])
        restrict = ids if restrict is None else restrict & ids
    if memory_id is not None:
        require(not filters)
        rows = [s.get(memory_id)]
    elif restrict is not None and not filters:
        rows = [s.get(i) for i in sorted(restrict)]
    else:
        rows = s.select(**filters)
    ranked = []
    for m in rows:
        if restrict is not None and m["memory_id"] not in restrict:
            continue
        s.count("decay_calculations")
        d = decay(m, now, s.cfg)
        ctx = contextual(m, criteria, s.cfg) if criteria else None
        values = dict(
            query=int(query_category == m["observation_category"])
            if query_category
            else None,
            context=ctx["score"] if ctx else None,
            time=d["factor"],
            association=link["score"] if link else None,
            importance=m["importance_score"],
            recurrence=1 if pattern else None,
            coverage=m["importance_explanation"]["features"]["coverage"],
        )
        ranked.append(
            dict(
                **evidence(m),
                **weighted(FACTORS, values, s.cfg.weights),
                context_criteria=criteria,
                context=ctx,
                decay=d,
                status=m["memory_status"],
                criteria=dict(
                    category=query_category,
                    association_id=association_id,
                    pattern_id=pattern_id,
                    filters=filters,
                ),
                limitations=["UNCALIBRATED_OR_EXPERIMENTAL"]
                if m["evidence"]["disposition"] == "UNCERTAIN"
                else [],
            )
        )
    ranked.sort(
        key=lambda x: (
            -(x["score"] if x["score"] is not None else -1),
            x["occurred"],
            x["memory_id"],
        )
    )
    for i, x in enumerate(ranked, 1):
        x.update(position=i, ordering="DESC_SCORE_THEN_UTC_THEN_MEMORY_ID")
    return dict(
        items=ranked[offset : offset + limit],
        next_offset=offset + limit if offset + limit < len(ranked) else None,
        calculated_at=now,
        total=len(ranked),
    )


def explain_memory_ranking(s: Snapshot, memory_id: str, **criteria: Any) -> Data:
    require(not {"offset", "limit", "memory_id"} & set(criteria))
    for offset in range(0, s.cfg.cap, 100):
        page = rank_relevant_memories(s, offset=offset, limit=100, **criteria)
        for x in page["items"]:
            if x["memory_id"] == memory_id:
                result: Data = x
                return result
        if page["next_offset"] is None:
            break
    require(False, "NOT_FOUND")
    return {}


def calculate_memory_relevance(s: Snapshot, memory_id: str, **criteria: Any) -> Data:
    page = rank_relevant_memories(s, memory_id=memory_id, **criteria)
    require(page["items"], "NOT_FOUND")
    result: Data = page["items"][0]
    return result

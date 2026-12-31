import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import timedelta

from eon_ems import Grant
from eon_ems.intelligence import Intelligence

from ems.storage_tests.test_storage import delivery
from ems.tests.test_ems import single

from .helpers import OPT, A, add, category, value

B = replace(A, grant=Grant("other", "one", True, True))


def test_scopes(host):
    core, i, _ = host
    x, y = add(core), add(core, 20, B)
    multi = Intelligence(core, (A, B), OPT)
    assert i.reconstruct_context(session_id="other")["error"] == "EMS_PERMISSION_DENIED"
    assert i.compare_memory_context(x, y)["error"] == "NOT_FOUND"
    assert i.rank_relevant_memories(memory_id=y)["error"] == "NOT_FOUND"
    assert i.create_memory_association(x, y)["error"] == "NOT_FOUND"
    narrow = Intelligence(
        core, (A, B), replace(OPT, context_fields=("interaction_id",))
    )
    pair = value(narrow.compare_memory_context(x, y))
    assert pair["score"] == 0 and pair["unmatched"] == ["interaction_id"]
    cross = value(multi.create_memory_association(x, y))
    assert cross["features"]["interaction"] == 0 and cross["features"]["session"] == 0
    assert not value(i.get_memory_associations(x))["items"]
    assert i.history("association", cross["id"])["error"] == "NOT_FOUND"
    assert (
        multi.calculate_context_relevance(x, {"identity": "person"})["error"]
        == "INVALID_REQUEST"
    )
    assert (
        Intelligence(core, replace(A, read=False)).get_memory_associations(x)["error"]
        == "EMS_PERMISSION_DENIED"
    )
    assert (
        Intelligence(core, (A, replace(B, write=False))).create_memory_association(
            y, x
        )["error"]
        == "EMS_PERMISSION_DENIED"
    )
    assert not value(i.get_detected_patterns())["items"]
    cat = category(core, x)
    assert (
        value(i.detect_observation_patterns("sessions", category=cat, minimum=2))[
            "pattern_id"
        ]
        is None
    )
    p = value(multi.detect_observation_patterns("sessions", category=cat, minimum=2))
    assert p["session_ids"] == ["local", "other"] and p["qualification"] == "QUALIFIED"
    assert i.get_pattern_evidence(p["id"])["error"] == "NOT_FOUND"
    assert value(multi.rank_relevant_memories(pattern_id=p["id"]))["total"] == 2


def test_association(host):
    core, i, _ = host
    x, y = add(core), add(core, 2)
    value(core.create_episode(A, [x, y], "lab"))
    for m in (x, y):
        value(core.associate_context(A, m, 1, "INTERACTION", "zone"))
    found = value(i.find_association_candidates(x))["items"]
    assert len(found) == 1 and set(found[0]["types"]) == {
        "session",
        "interaction",
        "episode",
        "time",
        "context",
        "category",
    }
    item = value(i.create_memory_association(x, y))
    assert item["status"] == "CANDIDATE" and item["source"] == x
    assert i.create_memory_association(x, y)["error"] == "DUPLICATE_INSIGHT"
    k = item["id"]
    value(i.update_association_status(k, 1, "ACTIVE"))
    assert all(
        r["contributions"]["association"] is not None
        for r in value(i.rank_relevant_memories(association_id=k))["items"]
    )
    assert (
        i.update_association_status(k, 1, "INVALIDATED")["error"] == "VERSION_CONFLICT"
    )
    value(i.update_association_status(k, 2, "SUPERSEDED"))
    assert len(value(i.history("association", k))["items"]) == 3
    rev = value(i.create_memory_association(y, x))
    value(i.update_association_status(rev["id"], 1, "REJECTED"))
    assert i.metrics()["associations_rejected"] == 1


def test_refresh_and_group(host):
    core, i, _ = host
    x = add(core)
    cat = category(core, x)
    assert (
        value(i.detect_observation_patterns("category", cat))["qualification"]
        == "BELOW_THRESHOLD"
    )
    y = add(core, 20)
    z = add(core, 50)
    assert (
        value(Intelligence(core, A).detect_observation_patterns("category", cat))[
            "pattern_id"
        ]
        is None
    )
    rec = value(i.detect_observation_patterns("category", cat))
    key = rec["id"]
    assert rec["memory_ids"] == [x, y, z] and rec["uncertainty"] == ["UNCERTAIN"]
    assert value(i.recalculate_pattern(key))["version"] == 1
    late = add(core, 10)
    assert value(i.get_pattern_evidence(key))["qualification"] == "STALE"
    assert not value(i.get_detected_patterns())["items"]
    assert value(i.recalculate_pattern(key))["memory_ids"] == [x, late, y, z]
    assert len(value(i.history("pattern", key))["items"]) == 2
    seq = value(i.detect_observation_patterns("sequence", sequence=[cat, cat]))
    assert seq["occurrences"] == 2 and seq["observation_count"] == 4
    end = "2020-01-02T00:00:21Z"
    window = value(
        i.detect_observation_patterns("window", cat, window="immediate", end=end)
    )
    assert window["observation_count"] == 3
    for m in [x, y]:
        value(core.associate_context(A, m, 1, "SESSION", "work"))
    p = value(
        i.detect_observation_patterns(
            "context", cat, minimum=2, authorized_context={"context_tag": "work"}
        )
    )
    assert p["memory_ids"] == [x, y]
    group = value(i.find_consolidation_candidates([x, y]))["items"][0]
    assert {"SHARED_CONTEXT", "REPEATED_CATEGORY", "EPISODE_SUGGESTION"} <= set(
        group["types"]
    )
    assert value(i.get_consolidation_history(x))["items"][0]["memory_ids"] == [x, y]
    assert value(core.get_memory(A, x))["version"] == 2
    value(core.update_memory(A, x, 2, memory_status="ARCHIVED"))
    assert value(i.recalculate_pattern(p["id"]))["qualification"] == "BELOW_THRESHOLD"
    assert value(i.get_consolidation_history(x))["items"][0]["status"] == "INVALIDATED"


def test_nonpositive(host):
    core, i, _ = host
    x = add(core)
    for n, status in enumerate(["ABSTAINED", "MODEL_UNAVAILABLE"]):
        raw = single()
        raw["id"] = str(n) * 32
        e = raw["estimate"]
        e["modalities"]["vision"].update(
            status=status,
            reason="LOW_SCORE" if not n else "ARTIFACT_MISSING",
            evidence=[],
        )
        e["status"] = status
        e["estimated_signals"]["category"] = None
        e["fusion"]["used"] = []
        raw["execution"] = "NO_FUSION"
        assert core.create_memory(A, delivery(raw))["status"] == "EVENT_INELIGIBLE"
    assert (
        value(i.detect_observation_patterns("category", category(core, x), minimum=2))[
            "observation_count"
        ]
        == 1
    )


def test_conflict_history(host):
    core, i, _ = host
    x, y = add(core, 1, seq=5), add(core, 2, seq=2)
    value(core.associate_context(A, x, 1, "SESSION", "red"))
    value(core.associate_context(A, y, 1, "SESSION", "blue"))
    value(core.update_memory(A, x, 2, kind="CONTRADICTS", target=y))
    items = value(i.detect_memory_conflicts(x, y, expected=1))["items"]
    found = {r["reason"]: r for r in items}
    assert {
        "CONTEXT_MISMATCH",
        "POSSIBLE_DUPLICATE",
        "SEQUENCE_TIMESTAMP",
        "EXPLICIT_CONTRADICTION",
        "CONCURRENT_UPDATE",
    } == set(found)
    key = found["CONTEXT_MISMATCH"]["id"]
    assert (
        i.resolve_memory_conflict(key, 1, "METADATA_CORRECTION", x)["error"]
        == "MISSING_CORRECTION"
    )
    value(i.resolve_memory_conflict(key, 1, "MANUAL_REVIEW"))
    value(core.associate_context(A, x, 3, "SESSION", "blue"))
    result = value(i.resolve_memory_conflict(key, 2, "METADATA_CORRECTION", x))
    assert result["status"] == "METADATA_CORRECTION"
    assert len(value(i.history("conflict", key))["items"]) == 3
    value(
        i.resolve_memory_conflict(
            found["POSSIBLE_DUPLICATE"]["id"], 1, "MARKED_DUPLICATE"
        )
    )
    assert len(value(i.get_memory_conflicts(y))["items"]) == 5
    assert len(value(core.list_memories(A))["memories"]) == 2


def test_invalidation_and_cleanup(host):
    core, i, t = host
    x, y = add(core), add(core, 1)
    db = core.store
    assoc = value(i.create_memory_association(x, y))
    value(i.update_association_status(assoc["id"], 1, "ACTIVE"))
    value(core.update_memory(A, x, 1, tag="revised"))
    assert value(i.get_memory_associations(x))["items"][0]["status"] == "INVALIDATED"
    value(i.find_consolidation_candidates([x, y]))
    p = value(i.detect_observation_patterns("category", category(core, x), minimum=2))
    rid = db.request_deletion(A, value(core.get_memory(A, y))["evidence_reference"])
    assert i.get_pattern_evidence(p["id"])["error"] == "NOT_FOUND"
    assert not value(i.get_memory_associations(x))["items"]
    assert not value(i.get_consolidation_history(x))["items"]
    assert db.execute_deletion(A, rid) == "COMPLETED"
    z = add(core, 3)
    value(i.create_memory_association(x, z))
    value(i.detect_observation_patterns("category", category(core, x), minimum=2))
    t[0] += timedelta(seconds=600)
    assert not value(i.get_detected_patterns())["items"]
    with closing(sqlite3.connect(db._path)) as c:
        for table in ("insights", "insight_versions", "insight_evidence"):
            assert not c.execute("SELECT * FROM " + table).fetchall()
        assert not c.execute("PRAGMA foreign_key_check").fetchall()

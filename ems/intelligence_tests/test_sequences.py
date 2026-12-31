"""Use synthetic test-only subsets of recorded ERS output. No new scores."""

from dataclasses import replace
from uuid import uuid4

from eon_ems.intelligence import Intelligence

from ems.storage_tests.test_storage import delivery
from ems.tests.test_ems import CTX, replay

from .helpers import OPT, A, add, category, value


def acoustic(core, n):
    d = replay()
    d["id"] = uuid4().hex
    d["requested"] = ["audio"]
    e = d["estimate"]
    for k in ("vision", "video"):
        e["modalities"][k].update(status="DISABLED", reason="DISABLED", evidence=[])
        for field in ("input_sha256", "media", "timing"):
            d[field].pop(k)
    label = e["modalities"]["audio"]["evidence"][0]["prediction"]["label_id"]
    e["estimated_signals"]["category"] = {
        "neu": "neutral",
        "sad": "sad",
        "hap": "happy",
        "ang": "angry",
    }[label]
    e["status"] = "SUCCESS"
    e["fusion"]["used"] = ["audio"]
    e["conflict"] = {"status": "INSUFFICIENT_INFORMATION"}
    d["execution"] = "SINGLE_CHANNEL"
    sample = delivery(d)
    sample = replace(
        sample,
        response=sample.response.replace(
            b"03:00:00+03:00", f"03:00:{n:02}+03:00".encode()
        ),
        context={**CTX, "sequence": n},
    )
    result = core.create_memory(A, sample)
    assert result["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY"
    return result["id"]


def test_distinct_sequence(host):
    core, i, _ = host
    x, y = add(core), acoustic(core, 1)
    cats = [category(core, x), category(core, y)]
    assert cats[0] != cats[1]
    assert (
        value(i.detect_observation_patterns("sequence", sequence=cats))["pattern_id"]
        is None
    )
    a, b = add(core, 2), acoustic(core, 3)
    p = value(i.detect_observation_patterns("sequence", sequence=cats))
    assert p["memory_ids"] == [x, y, a, b] and p["occurrences"] == 2
    conflicts = value(i.detect_memory_conflicts(x, y))
    issue = next(
        q for q in conflicts["items"] if q["reason"] == "SIMULTANEOUS_DIFFERENCE"
    )
    assert (
        i.resolve_memory_conflict(issue["id"], 1, "SOURCE_EVIDENCE", "wrong")["error"]
        == "MISSING_EVIDENCE"
    )
    decision = value(
        i.resolve_memory_conflict(
            issue["id"], 1, "SOURCE_EVIDENCE", issue["evidence"][0]["source_event_id"]
        )
    )
    assert decision["status"] == "SOURCE_EVIDENCE" and len(decision["evidence"]) == 2
    assert value(i.rank_relevant_memories(modality="audio"))["total"] == 2


def test_sequence_boundary_tie(host):
    core, i, _ = host
    ids = [add(core, n) for n in (0, 1, 1, 2)]
    cat = category(core, ids[0])
    result = value(i.detect_observation_patterns("sequence", sequence=[cat, cat]))
    assert result["qualification"] == "BELOW_THRESHOLD"
    assert result["occurrences"] == 0 and result["pattern_id"] is None


def test_timeout_and_privacy(host, caplog):
    core, i, _ = host
    caplog.set_level("INFO", logger="eon_ems.memory")
    for n in range(20):
        add(core, n)
    short = Intelligence(core, A, replace(OPT, timeout_ms=1))
    assert short.rank_relevant_memories()["error"] == "QUERY_TIMEOUT"
    assert value(i.rank_relevant_memories())["total"] == 20
    assert not value(
        i.rank_relevant_memories(
            authorized_context={"application_tag": "private_marker"}
        )
    )["items"]
    assert "private_marker" not in str([vars(r) for r in caplog.records])
    assert short.metrics()["database_errors"] == 1

"""Synthetic contract mutations of the Phase 1 engineering fixture."""

from dataclasses import replace

import pytest
from eon_ems.memory import MemoryEngine, Policy, assess
from eon_ems.storage import StorageError

from ems.storage_tests.test_storage import A, delivery
from ems.tests.test_ems import replay, single


def test_review_only(core):
    d = delivery()
    assert core.evaluate_eligibility(A, d)["status"] == "ELIGIBLE_WITH_UNCERTAINTY"
    for engine, access in [
        (MemoryEngine(core.store), A),
        (core, replace(A, review=False)),
        (MemoryEngine(core.store, Policy(True, enabled=("audio",))), A),
    ]:
        result = engine.process_event(replace(access, diagnostics=False), d)
        assert result["status"] == "EVENT_INELIGIBLE"
    assert not core.store.list_events(A)["events"]
    r = core.create_memory(A, d)
    assert r["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY"
    m = core.get_memory(A, r["id"])["result"]
    assert m["decision"] == r["result"] and m["memory_type"] == "UNCERTAIN_OBSERVATION"
    assert (
        m["observation_type"] == "FACIAL_EXPRESSION"
        and m["evidence"]["calibration"] == "UNVALIDATED"
    )
    assert m["evidence"] == core.store.get_event(A, m["evidence_reference"])
    assert (
        m["source_modality"] == ["vision"]
        and m["input_quality_metadata"]["vision"]["resolution_valid"]
    )
    assert m["audit_reference"] in {x["id"] for x in core.store.audit(A)}
    assert core.process_event(A, d)["id"] == r["id"]
    assert core.metrics()["duplicates"] == 1 and core.metrics()["created"] == 1


def test_multimodal_and_conflict(core):
    d = replay()
    conflict = core.process_event(A, delivery(d))
    assert conflict["result"]["decision"] == "INELIGIBLE_CONFLICT"
    assert not conflict["result"]["memory_id"]
    d["id"] = delivery_id()
    d["requested"].remove("audio")
    d["input_sha256"].pop("audio")
    e = d["estimate"]
    e["modalities"]["audio"].update(status="DISABLED", reason="DISABLED", evidence=[])
    e["fusion"]["used"] = ["vision", "video"]
    e["status"] = "SUCCESS"
    e["estimated_signals"]["category"] = e["modalities"]["vision"]["evidence"][0][
        "prediction"
    ]["label_id"]
    e["conflict"] = {"status": "NO_CONFLICT_DETECTED"}
    d["execution"] = "MULTIMODAL"
    r = core.process_event(A, delivery(d))
    assert r["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY", r
    assert core.get_memory(A, r["id"])["result"]["observation_type"] == "MULTIMODAL"


def delivery_id():
    from uuid import uuid4

    return uuid4().hex


@pytest.mark.parametrize(
    "state,reason",
    [
        ("ABSTAINED", "LOW_SCORE"),
        ("INSUFFICIENT_EVIDENCE", "NO_FACE_DETECTED"),
        ("MODEL_UNAVAILABLE", "ARTIFACT_MISSING"),
        ("MODALITY_UNAVAILABLE", "DISABLED"),
        ("PROCESSING_ERROR", "INVALID_NETWORK_OUTPUT"),
    ],
)
def test_nonpositive(core, state, reason):
    d = single()
    e = d["estimate"]
    e["modalities"]["vision"].update(status=state, reason=reason, evidence=[])
    e["status"] = state
    e["estimated_signals"]["category"] = None
    e["fusion"]["used"] = []
    d["execution"] = "NO_FUSION"
    r = core.process_event(A, delivery(d))["result"]
    assert r["decision"] == "INELIGIBLE_" + state and not r["memory_id"]
    assert not core.list_memories(A)["result"]["memories"]
    assert core.store.get_event(A, r["event_id"])["disposition"] == state


def test_malformed(core):
    d = delivery()
    for data in [
        b"{}",
        b"!",
        b"x" * 4194305,
        d.response.replace(b"2020-01", b"2020-13"),
        b'{"id":"a","id":"b"}',
    ]:
        assert (
            core.process_event(A, replace(d, response=data))["status"]
            == "EVENT_REJECTED"
        )
    x = single()
    x["schema_version"] = "2"
    assert (
        core.process_event(A, delivery(x))["result"]["decision"]
        == "REJECTED_SCHEMA_MISMATCH"
    )
    x = single()
    x.pop("config_sha256")
    assert core.process_event(A, delivery(x))["error"] == "INVALID_PROVENANCE"
    x = single()
    x["media"]["vision"]["quality_metrics"]["brightness"] = "invalid"
    assert core.process_event(A, delivery(x))["error"] == "INVALID_QUALITY"
    assert core.store.list_events(A)["events"] == []


def test_priority(core):
    p = Policy(True)
    assert assess({}, p, "t")["importance_score"] is None
    for v in (0, 1):
        assert assess({"coverage": v}, p, "t")["importance_score"] == v
    f = {"coverage": 1, "unclipped_fraction": 0}
    assert assess(f, p, "t") == assess(f, p, "t")
    assert (
        assess(f, p, "t")["importance_score"]
        != assess(f, Policy(weights=(1, 2, 1)), "t")["importance_score"]
    )
    assert (
        assess(f, Policy(scoring_version="v2"), "t")["importance_score_version"] == "v2"
    )
    for x in (-1, 2, True, float("nan"), "string"):
        with pytest.raises(StorageError):
            assess({"coverage": x}, p, "t")
    with pytest.raises(StorageError):
        Policy(weights=(0, 0, 0))
    d = single()
    d.pop("media")
    r = core.process_event(A, delivery(d))
    mem = core.get_memory(A, r["id"])["result"]
    assert mem["importance_explanation"]["missing"] == ["unclipped_fraction", "context"]


def test_measured_signal_feature(core):
    d = single()
    d["media"]["vision"]["quality_metrics"]["exposure_ratio"] = 1.5
    assert core.process_event(A, delivery(d))["error"] == "INVALID_QUALITY"
    d["media"]["vision"]["quality_metrics"]["exposure_ratio"] = 0.75
    rec = core.process_event(A, delivery(d))
    m = core.get_memory(A, rec["id"])["result"]
    assert m["importance_explanation"]["features"]["unclipped_fraction"] == 0.25
    assert m["importance_score"] == 0.75

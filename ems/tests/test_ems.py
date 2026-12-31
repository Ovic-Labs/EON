"""Isolated contract mutations. No model inference is simulated by the SDK."""

import ast
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from eon_ems import (
    EMS,
    Context,
    EMSException,
    Grant,
    configuration,
    defaults,
    validate,
    verify_source,
)
from eon_ems.lifecycle import permits
from eon_ems.validation import SCHEMA
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
CTX = Context(
    schema_version="1.0.0",
    session_id="local",
    interaction_id="one",
    sequence=2,
    environment="APPLICATION",
    application_tag=None,
    related_event_ids=[],
)
AUTH = Grant("local", "one", True, True)


def replay():
    return json.loads((ROOT / "tests/fixtures/ers-response.json").read_bytes())["body"]


def encode(d):
    return json.dumps(d).encode()


def single():
    d = replay()
    d["requested"] = ["vision"]
    e = d["estimate"]
    for k in ["audio", "video"]:
        e["modalities"][k].update(status="DISABLED", reason="DISABLED", evidence=[])
        for name in ["input_sha256", "timing", "media"]:
            d[name].pop(k)
    e["status"] = "SUCCESS"
    e["estimated_signals"]["category"] = e["modalities"]["vision"]["evidence"][0][
        "prediction"
    ]["label_id"]
    e["fusion"]["used"] = ["vision"]
    e["conflict"] = {"status": "INSUFFICIENT_INFORMATION"}
    e["uncertainty"]["sources"] = ["UNCALIBRATED_MODEL"]
    d["execution"] = "SINGLE_CHANNEL"
    return d


def ingest(d, engine=None, **kw):
    result = (engine or EMS()).ingest(encode(d), CTX, grant=AUTH, **kw)
    validate("Result", result)
    return result


def test_modules():
    graph = {}
    for path in (ROOT / "ems/python/src/eon_ems").glob("*.py"):
        deps = set()
        for n in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
            if isinstance(n, ast.ImportFrom):
                assert not (n.module or "").startswith(("eon_ers", "preview"))
                if n.level:
                    deps.add(n.module)
            if isinstance(n, ast.Import):
                assert all(
                    not a.name.startswith(("eon_ers", "preview")) for a in n.names
                )
        graph[path.stem] = deps
    while graph:
        leaves = {k for k, v in graph.items() if v.isdisjoint(graph)}
        assert leaves, "circular dependency"
        for k in leaves:
            del graph[k]


def test_contracts():
    Draft202012Validator.check_schema(SCHEMA)
    assert sum(1 for d in SCHEMA["$defs"].values() if "properties" in d) == 12
    assert configuration((ROOT / "ems/examples/config.json").read_bytes()) == defaults()
    h = EMS().health()
    validate("Health", h)
    assert not any(h[k] for k in ["deletion", "storage", "retrieval", "encryption"])
    e = ingest(replay())["event"]
    episode = dict(
        schema_version="1.0.0",
        episode_id="test",
        context=e["context"],
        source=e["provenance"],
        event_refs=[e["event_id"]],
        temporal=e["temporal"],
        lifecycle=dict(
            schema_version="1.0.0",
            state="RECEIVED",
            changed_at=e["temporal"]["ingested_at"],
        ),
    )
    validate("Episode", episode)


@pytest.mark.parametrize(
    "change",
    [
        {"retention_seconds": 1},
        {"raw_media": True},
        {"engine": "unknown"},
        {"version": "1"},
        {"persistent_storage": True},
        {"ers_enabled": False, "allow_review": True},
        {"limit_bytes": 1},
        {"secret": "hidden"},
        {"duplicate_capacity": False},
        {"log_level": "TRACE"},
    ],
)
def test_bad_configuration(change):
    with pytest.raises(EMSException, match="EMS_CONFIGURATION_ERROR"):
        EMS({**defaults(), **change})


def test_original_and_observation():
    source = replay()
    r = ingest(source)
    e = r["event"]
    assert r["candidate"] is None and r["error"]["code"] == "EMS_INSUFFICIENT_EVIDENCE"
    assert len(e["observations"]) == 7 and e["reported_category"] is None
    assert e["conflict"] == "SIGNIFICANT_DISAGREEMENT"
    assert (
        e["observations"][0]["scores"]
        == source["estimate"]["modalities"]["vision"]["evidence"][0]["scores"]
    )
    assert verify_source(e, encode(source), AUTH)
    with pytest.raises(EMSException, match="INTEGRITY"):
        verify_source(e, b"changed", AUTH)
    assert e["provenance"]["source_version"] is None
    assert e["temporal"]["occurred_at"].endswith("Z")


def test_review_opt_in():
    d = single()
    assert ingest(d)["candidate"] is None
    cfg = defaults()
    cfg["allow_review"] = True
    r = ingest(d, EMS(cfg), ers_version="0.6.1")
    assert r["candidate"]["category"] == "REVIEW"
    assert r["event"]["disposition"] == "UNCERTAIN"
    assert r["transitions"] == ["RECEIVED", "VALIDATING", "ACCEPTED"]
    assert [o["disposition"] for o in r["event"]["observations"]][1:] == [
        "MODALITY_UNAVAILABLE"
    ] * 2
    assert "confidence" not in r["event"]


@pytest.mark.parametrize(
    "status,reason,code",
    [
        ("ABSTAINED", "LOW_SCORE", "EMS_EVENT_ABSTAINED"),
        ("INSUFFICIENT_EVIDENCE", "NO_FACE_DETECTED", "EMS_INSUFFICIENT_EVIDENCE"),
        ("MODEL_UNAVAILABLE", "ARTIFACT_MISSING", "EMS_MODEL_UNAVAILABLE"),
        ("MODALITY_UNAVAILABLE", "UNAVAILABLE", "EMS_MODALITY_UNAVAILABLE"),
        ("INVALID_INPUT", "BAD_INPUT", "EMS_INVALID_EVENT"),
        ("PROCESSING_ERROR", "INVALID_NETWORK_OUTPUT", "EMS_PROCESSING_ERROR"),
    ],
)
def test_negative(status, reason, code):
    d = single()
    e = d["estimate"]
    e["modalities"]["vision"].update(status=status, reason=reason, evidence=[])
    e["status"] = status
    e["estimated_signals"]["category"] = None
    e["fusion"]["used"] = []
    d["execution"] = "NO_FUSION"
    r = ingest(d)
    assert not r["candidate"] and r["error"]["code"] == code
    assert r["event"]["observations"][0]["reason"] == reason


def test_missing_metadata():
    d = single()
    row = d["estimate"]["modalities"]["vision"]["evidence"][0]
    del row["model"], row["uncertainty"]
    o = ingest(d)["event"]["observations"][0]
    assert (
        o["model_id"] is None
        and o["calibration"] is None
        and o["disposition"] == "UNCERTAIN"
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["estimate"]["modalities"]["vision"]["evidence"][0]["model"].update(
            stage="VALIDATED"
        ),
        lambda d: d["estimate"]["modalities"]["vision"]["evidence"][0][
            "uncertainty"
        ].update(calibration="VALIDATED"),
        lambda d: d["estimate"]["modalities"]["vision"]["evidence"][0][
            "uncertainty"
        ].update(entropy=0.9),
        lambda d: d.update(schema_version="2"),
        lambda d: d.pop("schema_version"),
        lambda d: d.pop("id"),
        lambda d: d.update(mode="FIXTURE_TEST"),
        lambda d: d.update(untrusted="secret"),
        lambda d: d["estimate"].pop("timestamp"),
        lambda d: d["estimate"].update(timestamp="2026-01-01T12:00:00"),
        lambda d: d["estimate"]["estimated_signals"].update(
            probabilities_validated=True
        ),
        lambda d: d["estimate"]["modalities"]["vision"]["evidence"][0]["scores"].update(
            other=2
        ),
    ],
)
def test_malformed(mutate):
    d = single()
    mutate(d)
    r = ingest(d)
    assert (
        r["outcome"] == "REJECTED"
        and r["event"] is None
        and r["error"]["code"]
        in ("EMS_SCHEMA_VERSION_UNSUPPORTED", "EMS_ERS_SCHEMA_MISMATCH")
    )


def test_unauthorized_before_read():
    calls = []

    def read():
        calls.append(1)
        return b""

    for grant in [
        None,
        Grant("wrong", "one", True, True),
        Grant("local", "one", False, True),
        Grant("local", "one", True, False),
    ]:
        r = EMS().ingest(read, CTX, grant=grant)
        assert r["error"]["code"] == "EMS_PERMISSION_DENIED"
    assert not calls


def test_ers_down_safe(caplog):
    audit = []

    def fail():
        raise ConnectionRefusedError("sensitive_path")

    e = EMS(audit=lambda out, code: audit.append((out, code)))
    r = e.ingest(fail, CTX, grant=AUTH)
    assert r["error"]["code"] == "EMS_ERS_CONNECTION_ERROR"
    assert "sensitive_path" not in str(r) + str(audit) + caplog.text
    d = single()
    d["media"]["vision"]["raw"] = "private_pixels"
    result = ingest(d, e)
    assert (
        result["event"]
        and "private_pixels"
        not in str(result) + str(audit) + str(vars(e)) + caplog.text
    )
    assert audit[0] == ("REJECTED", "EMS_ERS_CONNECTION_ERROR")


def test_context():
    ctx = dict(CTX)
    ctx.pop("session_id")
    r = EMS().ingest(encode(single()), ctx, grant=AUTH)
    assert r["error"]["code"] == "EMS_VALIDATION_ERROR"
    with pytest.raises(EMSException):
        validate("Context", dict(CTX, email="private"))
    with pytest.raises(EMSException):
        validate("Event", dict(ingest(single())["event"], image="private"))


def test_utc_and_session():
    d = single()
    d["estimate"]["timestamp"] = "2025-02-01T03:30:00+03:30"
    assert (
        ingest(d)["event"]["temporal"]["occurred_at"] == "2025-02-01T00:00:00.000000Z"
    )
    assert not ingest(d, session_start=datetime(2025, 3, 1, tzinfo=UTC))["event"]
    assert not ingest(d, session_end=datetime(2025, 1, 1, tzinfo=UTC))["event"]


def test_replays_bounded():
    e = EMS(dict(defaults(), duplicate_capacity=1))
    d = single()
    with ThreadPoolExecutor(4) as pool:
        outcomes = list(pool.map(lambda _: ingest(d, e)["outcome"], range(6)))
    assert outcomes.count("DUPLICATE") == 5
    ingest(dict(d, id="a" * 32), e)
    assert ingest(d, e)["outcome"] != "DUPLICATE"


def test_lifecycle():
    assert permits("RECEIVED", "VALIDATING") and permits("ACTIVE", "EXPIRED")
    assert not permits("RECEIVED", "DELETED") and not permits("DELETED", "ACTIVE")
    assert not permits("ACCEPTED", "ACTIVE") and not permits(
        "REJECTED", "PENDING_STORAGE"
    )


def test_bad_wire_limits_and_recovery():
    e = EMS()
    for bad in [b"{", b'{"a":0,"a":1}', b'{"x":NaN}', b"[]", b"abc", b"0" * 4194305]:
        assert e.ingest(bad, CTX, grant=AUTH)["outcome"] == "REJECTED"
    assert ingest(single(), e)["event"]
    cfg = defaults()
    cfg["ers_enabled"] = False
    assert ingest(single(), EMS(cfg))["error"]["code"] == "EMS_FEATURE_UNAVAILABLE"


@pytest.mark.parametrize(
    "status,expected",
    [
        ("INVALID_AUDIO", "EMS_INVALID_EVENT"),
        ("TIMEOUT", "EMS_PROCESSING_ERROR"),
        ("MODEL_UNAVAILABLE", "EMS_MODEL_UNAVAILABLE"),
    ],
)
def test_http_failures(status, expected):
    r = ingest({"id": None, "error": status, "status": status})
    assert r["error"]["code"] == expected and r["event"] is None


def test_inconsistent_summary():
    d = single()
    d["estimate"]["estimated_signals"]["category"] = "unsupported"
    assert ingest(d)["error"]["code"] == "EMS_ERS_SCHEMA_MISMATCH"
    d = single()
    d["estimate"]["modalities"]["vision"]["evidence"][0]["extra"] = 123
    assert not ingest(d)["event"]


def test_bad_timestamp_resolution():
    d = single()
    d["estimate"]["timestamp"] = "2025-01-01T00:00:00+01:90"
    assert not ingest(d)["event"]


def test_invalid_result_transition():
    r = ingest(single())
    r["transitions"].append("DELETED")
    with pytest.raises(EMSException):
        validate("Result", r)

"""Authorized engineering fixtures through real SQLite and HTTP."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from eon_ems.public import APIError, ERSConnector
from eon_ems.public.contract import ARGS, GET

from ems.storage_tests.test_storage import delivery
from ems.tests.test_ems import single

from .helpers import host


def send(c, d=None):
    d = d or delivery()
    return ERSConnector(c).ingest(d.response, d.context, d.ers_version)


def test_every_operation():
    with host(clock=lambda: datetime(2020, 1, 3, tzinfo=UTC)) as (c, _, s, url):
        seen = set()

        def run(op, **p):
            r = c.call(op, **p)
            seen.add(op)
            return r

        for op in GET:
            run(op)
        d = delivery()
        first = send(c, d)
        seen.add("create_memory")
        assert first["data"]["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY"
        assert send(c, d)["data"]["status"] == "MEMORY_ALREADY_EXISTS"
        x = first["data"]["memory_id"]
        y = send(c)["data"]["memory_id"]
        one = dict(memory_id=x)
        pair = dict(source=x, target=y)
        full = run("get_memory", **one)
        assert asyncio.run(c.acall("get_memory", **one)) == full
        assert run("provenance", **one) == full["evidence"]["provenance"]
        assert run("list_memories", limit=1)["next_cursor"]
        assert len(list(c.memories(limit=1))) == 2
        run("update_memory", **one, expected=1, tag="alpha")
        with pytest.raises(APIError, match="EMS_CONFLICT_DETECTED"):
            c.call("update_memory", **one, expected=1, tag="beta")
        run("associate_context", **one, expected=2, level="SESSION", tag="desk")
        assert run("get_context", **one)["tag"] == "desk"
        assert len(run("memory_history", **one)["items"]) == 3
        ep = run("create_episode", ids=[x, y], tag="sample")["id"]
        assert run("get_episode", episode_id=ep)["version"] == 1
        assert (
            run("update_episode", episode_id=ep, ids=[], tag="updated", expected=1)[
                "version"
            ]
            == 2
        )
        assert len(run("episode_history", episode_id=ep)["items"]) == 2
        assert len(run("episode_memories", episode_id=ep)["memories"]) == 2
        assert len(run("episode_timeline", episode_id=ep)["records"]) == 2
        assert run("list_episodes")["items"][0]["id"] == ep
        for op in (
            "compare_memory_context",
            "compare_memory_timestamps",
            "get_temporal_relationship",
        ):
            run(op, **pair)
        assert (
            run("calculate_context_relevance", **one, criteria={"context_tag": "desk"})[
                "score"
            ]
            == 1
        )
        for op in (
            "reconstruct_context",
            "reconstruct_event_sequence",
            "get_memories_by_time_window",
        ):
            assert len(run(op, window="historical")["records"]) == 2
        for op in ("get_contextual_associations", "find_association_candidates"):
            assert run(op, source=x)["items"]
        aid = run("create_memory_association", **pair)["id"]
        run(
            "update_association_status", association_id=aid, expected=1, status="ACTIVE"
        )
        assert run("get_memory_associations", **one)["items"][0]["status"] == "ACTIVE"
        assert len(run("history", kind="association", item_id=aid)["items"]) == 2
        for op in ("detect_observation_patterns", "analyze_temporal_patterns"):
            pat = run(
                op,
                pattern_type="category",
                category=full["observation_category"],
                minimum=2,
            )["id"]
        assert run("get_detected_patterns")["items"]
        for op in ("get_pattern_evidence", "recalculate_pattern"):
            assert run(op, pattern_id=pat)["qualification"] == "QUALIFIED"
        assert (
            run("rank_relevant_memories", association_id=aid, pattern_id=pat)["total"]
            == 2
        )
        for op in (
            "evaluate_memory_decay",
            "calculate_memory_relevance",
            "explain_memory_ranking",
        ):
            run(op, **one)
        case = run("detect_memory_conflicts", **pair, expected=1)["items"][0]
        assert run("get_memory_conflicts", **one)["items"]
        run(
            "resolve_memory_conflict",
            conflict_id=case["id"],
            expected=1,
            status="MANUAL_REVIEW",
        )
        assert len(run("history", kind="conflict", item_id=case["id"])["items"]) == 2
        assert run("find_consolidation_candidates", memory_ids=[x, y])["items"]
        assert run("get_consolidation_history", **one)["items"]
        run(
            "update_association_status",
            association_id=aid,
            expected=2,
            status="INVALIDATED",
        )
        events = run("events")["items"]
        assert len([e for e in events if e["event_type"] == "ems.memory.created"]) == 2
        assert events[0]["correlation_id"] == first["request_id"]
        deletion = run("request_deletion", **one)["deletion_id"]
        assert run("deletion_status", deletion_id=deletion)["status"] == "REQUESTED"
        with pytest.raises(APIError, match="EMS_MEMORY_NOT_FOUND"):
            c.get_memory(x)
        assert run("execute_deletion", deletion_id=deletion)["status"] == "COMPLETED"
        assert all(x not in e["memory_ids"] for e in run("events")["items"])
        assert not run("get_detected_patterns")["items"]
        assert seen == set(ARGS)


@pytest.mark.parametrize(
    "status,reason",
    [
        ("ABSTAINED", "LOW_SCORE"),
        ("MODEL_UNAVAILABLE", "ARTIFACT_MISSING"),
        ("MODALITY_UNAVAILABLE", "UNAVAILABLE"),
        ("INSUFFICIENT_EVIDENCE", "NO_FACE_DETECTED"),
    ],
)
def test_nonpositive(status, reason):
    with host() as (c, clients, _, _):
        d = single()
        e = d["estimate"]
        e["modalities"]["vision"].update(status=status, reason=reason, evidence=[])
        e["status"] = status
        e["estimated_signals"]["category"] = None
        e["fusion"]["used"] = []
        d["execution"] = "NO_FUSION"
        r = send(clients["ERS"], delivery(d))["data"]
        assert r["status"] == "EVENT_INELIGIBLE" and not r.get("memory_id")
        assert not list(c.memories()) and not c.call("events")["items"]


def test_retention_and_errors():
    clock = [datetime(2020, 1, 3, tzinfo=UTC)]
    with host(clock=lambda: clock[0], ttl=60) as (c, clients, server, url):
        x = send(c)["data"]["memory_id"]
        clock[0] += timedelta(seconds=61)
        assert not list(c.memories()) and not c.call("events")["items"]
        with pytest.raises(APIError, match="EMS_MEMORY_NOT_FOUND"):
            c.get_memory(x)
        d = single()
        d.update(schema_version="other", id=uuid4().hex)
        with pytest.raises(APIError, match="EMS_SCHEMA_VERSION_UNSUPPORTED"):
            send(c, delivery(d))
        with pytest.raises(APIError, match="EMS_ERS_CONNECTION_ERROR"):
            ERSConnector(c).ingest(
                lambda: (_ for _ in ()).throw(ConnectionError()), {}, "0"
            )
        with pytest.raises(APIError, match="EMS_EVENT_REJECTED"):
            ERSConnector(c).ingest(b"{}", {}, "0")
        server.service.core.store.close()
        assert c.call("health/live")["live"]
        with pytest.raises(APIError, match="EMS_STORAGE_UNAVAILABLE"):
            c.call("health/ready")

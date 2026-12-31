from dataclasses import replace

import pytest
from eon_ems.intelligence import Config, Intelligence, compare
from eon_ems.intelligence.rules import decay
from eon_ems.storage import StorageError

from .helpers import OPT, A, add, category, value

T = "2020-01-02T00:00:00Z"


def test_temporal_math():
    a = "2025-11-02T01:30:00-04:00"
    b = "2025-11-02T01:30:00-05:00"
    assert compare(a, b)["seconds"] == 3600
    assert compare(a, b, first_end=b)["relationship"] == "OVERLAPS"
    assert compare(b, a)["relationship"] == "AFTER"
    assert compare(None, b)["relationship"] == "UNKNOWN"
    assert compare(a, a)["relationship"] == "SAME_TIMESTAMP"
    assert compare(a, b, window=3600)["proximity"] == "WITHIN_WINDOW"
    assert compare(a, b, skew=3601)["ordering_uncertain"]
    for x in ["", "2020-03-08T01:30:00", "2020-02-31T00:00:00Z"]:
        with pytest.raises(StorageError):
            compare(a, x)


def test_order(host):
    core, i, _ = host
    late = add(core, 950)
    early = add(core)
    tied = add(core)
    ep = value(core.create_episode(A, [late, early], "test"))
    out = value(i.reconstruct_event_sequence(session_id="local", interaction_id="one"))
    assert out["records"][-1]["memory_id"] == late
    assert out["ordering_uncertain"] and out["gaps"] and out["missing"]
    assert all(m["delayed"] for m in out["records"])
    assert out["records"][0]["original_timestamp"].endswith("+00:00")
    assert value(i.compare_memory_timestamps(early, tied))["ordering_uncertain"]
    assert len(value(i.reconstruct_context(episode_id=ep["id"]))["records"]) == 2
    assert len(value(i.reconstruct_context(around=early))["records"]) == 2
    assert (
        len(
            value(
                i.reconstruct_context(
                    source_event_id=out["records"][-1]["source_event_id"]
                )
            )["records"]
        )
        == 1
    )
    assert (
        len(
            value(i.get_memories_by_time_window("immediate", "2020-01-02T00:00:10Z"))[
                "records"
            ]
        )
        == 2
    )
    assert i.reconstruct_context(start="bad")["error"] == "INVALID_TIME"
    page = value(i.reconstruct_context(limit=2))
    assert (
        value(i.reconstruct_context(after=page["next_cursor"]))["records"][0][
            "memory_id"
        ]
        == late
    )
    assert value(i.compare_memory_context(early, late))["matched"] == [
        "environment",
        "episode_id",
        "interaction_id",
        "session_id",
    ]


def test_ranking(host):
    core, i, _ = host
    x, y = add(core), add(core)
    z = add(core, 100)
    ids = [x, y, z]
    out = value(i.rank_relevant_memories())
    assert [m["memory_id"] for m in out["items"]] == [z, *sorted([x, y])]
    assert value(i.explain_memory_ranking(x)) in out["items"]
    assert (
        value(i.rank_relevant_memories(limit=1, offset=1))["items"] == out["items"][1:2]
    )
    assert all("association" in m["missing"] for m in out["items"])
    value(core.associate_context(A, x, 1, "INTERACTION", "desk"))
    value(core.associate_context(A, y, 1, "INTERACTION", "away"))
    criteria = {"context_tag": "desk"}
    assert value(i.calculate_context_relevance(x, criteria))["score"] == 1
    assert value(i.calculate_context_relevance(z, criteria))["incomplete"]
    assert (
        len(value(i.rank_relevant_memories(authorized_context=criteria))["items"]) == 1
    )
    assert (
        value(
            i.rank_relevant_memories(
                criteria=criteria, query_category=category(core, x)
            )
        )["items"][0]["memory_id"]
        == x
    )
    assert value(i.rank_relevant_memories(memory_id=y))["items"][0]["memory_id"] == y
    value(core.update_memory(A, y, 2, memory_status="ARCHIVED"))
    assert value(i.rank_relevant_memories(active_only=True))["total"] == len(ids) - 1
    changed = Intelligence(core, A, replace(OPT, weights=(0, 1, 0, 0, 0, 0, 0)))
    assert value(changed.calculate_memory_relevance(x, criteria=criteria))["score"] == 1
    assert value(i.calculate_memory_relevance(x, criteria=criteria))["score"] < 1


def test_decay(host):
    core, i, _ = host
    x = add(core)
    assert value(i.evaluate_memory_decay(x, T))["factor"] == 1
    result = value(i.evaluate_memory_decay(x))
    assert result["factor"] == 0.5
    audit = core.store.audit(A)[0]
    assert audit["at"] == result["calculated_at"]
    assert (
        audit["action"] == "EMS4_EVALUATE_MEMORY_DECAY_" + result["algorithm_version"]
    )
    assert value(i.evaluate_memory_decay(x, "2090-01-01T00:00:00Z"))["factor"] == 0
    assert value(i.evaluate_memory_decay(x, "2019-01-01T00:00:00Z"))["factor"] is None
    assert decay({"observation_type": "ACOUSTIC"}, T, OPT)["factor"] is None
    cfg = replace(OPT, half_lives=(1, 2, 3, 4))
    assert (
        decay(
            {"observation_type": "ACOUSTIC", "observation_timestamp": T},
            "2020-01-02T00:00:02Z",
            cfg,
        )["factor"]
        == 0.5
    )
    assert (
        value(
            Intelligence(core, A, cfg).evaluate_memory_decay(x, "2020-01-02T00:00:02Z")
        )["factor"]
        == 0.25
    )
    assert value(core.get_memory(A, x))["version"] == 1
    with pytest.raises(StorageError):
        Config(weights=(0,) * 7)

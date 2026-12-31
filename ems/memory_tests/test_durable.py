"""Adversarial and concurrency checks with real local files. Synthetic contract inputs only."""

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from eon_ems import Grant
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import SQLiteStore, StorageError

from ems.storage_tests.test_storage import A, delivery
from ems.tests.test_ems import CTX, single


def create(engine, d=None, a=A):
    r = engine.process_event(a, d or delivery())
    assert r["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY", r
    return r["id"]


def test_links_and_revision(core):
    m, n = create(core), create(core)
    original = core.get_memory(A, m)["result"]
    assert core.update_memory(A, m, 1, tag="first")["status"] == "OK"
    assert core.update_memory(A, m, 1, tag="lost")["error"] == "VERSION_CONFLICT"
    assert core.update_memory(A, m, 2, evidence={})["error"] == "INVALID_REQUEST"
    core.associate_context(A, m, 2, "SESSION", "shift")
    assert (
        core.associate_context(A, m, 3, "OTHER", "test")["error"] == "INVALID_CONTEXT"
    )
    assert core.get_context(A, m)["result"]["version"] == 2
    core.associate_context(A, m, 3, "INTERACTION", "turn")
    assert core.get_context(A, m)["result"]["tag"] == "turn"
    assert core.update_memory(A, m, 4, target=n, kind="CONTEXT")["status"] == "OK"
    ref = core.get_memory(A, n)["result"]["evidence_reference"]
    assert len(core.list_memories(A, context_id=ref)["result"]["memories"]) == 2
    r = core.update_memory(A, m, 5, target=n, kind="CONTRADICTS")
    assert (
        core.update_memory(A, m, 6, target=n, kind="CONTRADICTS")["error"]
        == "ASSOCIATION_CONFLICT"
    )
    assert any(
        x["resolution"] == "UNRESOLVED"
        for x in core.get_memory_associations(A, m)["result"]
    )
    core.update_memory(A, m, 6, unlink=r["result"]["link_id"])
    core.update_memory(A, m, 7, memory_status="ARCHIVED")
    assert (
        core.list_memories(A, status="ARCHIVED")["result"]["memories"][0]["memory_id"]
        == m
    )
    core.update_memory(A, m, 8, memory_status="ACTIVE")
    assert core.get_memory(A, m)["result"]["evidence"] == original["evidence"]
    assert [
        x["version"] for x in core.get_memory_history(A, m, after=3)["result"]
    ] == list(range(4, 10))
    assert (
        core.update_memory(A, m, 9, kind="RELATED", target=m)["error"]
        == "INVALID_RELATION"
    )


def test_order_and_filters(core):
    late = delivery()
    first = create(core)
    second = create(
        core, replace(late, response=late.response.replace(b"2020-01", b"2019-01"))
    )
    ep = core.create_episode(A, [first], "a")["result"]["id"]
    group = core.update_episode(A, ep, 1, [second], "b")["result"]
    assert group["memory_ids"] == [second, first] and len(group["history"]) == 2
    assert core.update_episode(A, ep, 1, [], "stale")["error"] == "VERSION_CONFLICT"
    assert core.update_episode(A, ep, 2, [second])["error"] == "INVALID_MEMBERSHIP"
    page = core.get_memories_by_episode(A, ep, limit=1)["result"]
    record = page["memories"][0]
    assert record["memory_id"] == second and record["episode_ids"] == [ep]
    assert (
        core.get_memory_by_source_event(A, record["source_event_id"])["result"]
        == record
    )
    assert (
        core.list_memories(A, cursor=page["next_cursor"])["result"]["memories"][0][
            "memory_id"
        ]
        == first
    )
    for result in [
        core.get_memories_by_session(A, "local"),
        core.get_memories_by_interaction(A, "one"),
        core.get_memories_by_modality(A, "vision"),
        core.get_memories_by_category(A, record["observation_category"]),
    ]:
        assert len(result["result"]["memories"]) == 2
    assert not core.get_memories_by_modality(A, "audio")["result"]["memories"]
    assert (
        len(
            core.get_memories_by_time_range(
                A, "2019-01-01T00:00:00Z", "2020-01-01T00:00:00Z"
            )["result"]["memories"]
        )
        == 1
    )
    for options in (
        {"limit": 101},
        {"unknown": True},
        {"cursor": "bad"},
        {"modality": "text"},
        {"status": "REMOVED"},
    ):
        assert core.list_memories(A, **options)["error"] == "INVALID_REQUEST"


def test_scope_and_logging(core, capsys):
    d = single()
    d["media"]["vision"]["raw"] = "EXCLUDED_CONTENT"
    m = create(core, delivery(d))
    g = replace(A, grant=Grant("other", "one", True, True))
    n = create(core, replace(delivery(), context={**CTX, "session_id": "other"}), g)
    assert core.get_memory(g, m)["error"] == "NOT_FOUND"
    assert core.get_memories_by_session(g, "local")["error"] == "EMS_PERMISSION_DENIED"
    assert core.update_memory(g, n, 1, kind="CONTEXT", target=m)["error"] == "NOT_FOUND"
    assert core.create_episode(g, [m, n], "tag")["error"] == "NOT_FOUND"
    assert (
        core.get_memory(replace(A, read=False), m)["error"] == "EMS_PERMISSION_DENIED"
    )
    assert (
        core.update_memory(replace(A, write=False), m, 1, tag="no")["error"]
        == "EMS_PERMISSION_DENIED"
    )
    seen = []

    def bad():
        seen.append(1)
        raise TimeoutError("EXCLUDED_CONTENT")

    d = replace(delivery(), response=bad)
    assert core.process_event(g, d)["error"] == "EMS_PERMISSION_DENIED" and not seen
    assert core.process_event(A, d)["error"] == "EMS_ERS_CONNECTION_ERROR"
    assert b"EXCLUDED_CONTENT" not in core.store._path.read_bytes()
    assert "EXCLUDED_CONTENT" not in str(core.get_memory(A, m)) + str(core.metrics())
    assert capsys.readouterr() == ("", "")


def test_races_and_retries(core):
    d = delivery()
    with ThreadPoolExecutor(4) as pool:
        receipts = list(pool.map(lambda _: core.process_event(A, d), range(6)))
        assert len({x["id"] for x in receipts}) == 1
        assert (
            sum(x["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY" for x in receipts) == 1
        )
        m = receipts[0]["id"]
        updates = list(
            pool.map(lambda i: core.update_memory(A, m, 1, tag=str(i)), range(3))
        )
        assert sorted(str(x["error"]) for x in updates) == [
            "None",
            "VERSION_CONFLICT",
            "VERSION_CONFLICT",
        ]
    assert (
        core.process_event(A, replace(d, response=d.response + b" "))["error"]
        == "SOURCE_CONFLICT"
    )
    assert len(core.list_memories(A)["result"]["memories"]) == 1


def test_transaction_and_integrity(core):
    d = delivery()
    with closing(sqlite3.connect(core.store._path)) as c:
        c.execute(
            "CREATE TRIGGER reject BEFORE INSERT ON core_history BEGIN SELECT RAISE(ABORT,'stop'); END"
        )
        assert core.process_event(A, d)["error"] == "INTEGRITY_ERROR"
        for name in [
            "events",
            "memories",
            "core_records",
            "core_history",
            "core_decisions",
            "audit",
        ]:
            assert c.execute("SELECT count(*) FROM " + name).fetchone() == (0,)
        c.execute("DROP TRIGGER reject")
        c.execute("BEGIN IMMEDIATE")
        assert core.process_event(A, d)["error"] == "STORAGE_BUSY"
        c.rollback()
        m = create(core, d)
        c.execute("UPDATE core_history SET entry=randomblob(48)")
        c.commit()
        assert core.get_memory(A, m)["error"] == "INTEGRITY_ERROR"
        assert core.metrics()["transaction_failures"] >= 2


def test_recovery_and_deletion(core):
    m, n = create(core), create(core)
    ep = core.create_episode(A, [m, n], "group")["result"]["id"]
    core.update_memory(A, m, 1, target=n, kind="RELATED")
    db = core.store
    p = db._path
    away = p.with_suffix(".moved")
    p.rename(away)
    assert core.health()["error"] == "STORAGE_UNAVAILABLE"
    assert core.process_event(A, delivery())["status"] == "STORAGE_UNAVAILABLE"
    away.rename(p)
    assert core.health()["status"] == "OK"
    event = core.get_memory(A, n)["result"]["evidence_reference"]
    rid = db.request_deletion(A, event)
    assert core.get_memory(A, n)["error"] == "NOT_FOUND"
    assert core.get_episode(A, ep)["error"] == "NOT_FOUND"
    assert core.get_memory(A, m)["result"]["episode_ids"] == []
    assert core.get_memory_associations(A, m)["result"] == []
    db.schedule_deletion(A, rid)
    db._advance(A, rid, "EXECUTING", ("SCHEDULED",))
    assert core.get_memory_history(A, n)["error"] == "NOT_FOUND"
    with closing(sqlite3.connect(p)) as c:
        c.execute(
            "CREATE TRIGGER stop BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'stop'); END"
        )
        with pytest.raises(StorageError):
            db.execute_deletion(A, rid)
        assert db.deletion_status(A, rid) == "FAILED"
        assert core.get_memory(A, n)["error"] == "NOT_FOUND"
        c.execute("DROP TRIGGER stop")
        assert db.execute_deletion(A, rid) == "COMPLETED"
        assert not c.execute(
            "SELECT * FROM core_history WHERE memory=?", (n,)
        ).fetchall()
        assert not c.execute("SELECT * FROM core_episodes").fetchall()
        assert not c.execute("PRAGMA foreign_key_check").fetchall()


def test_restart_expiry(tmp_path):
    t = datetime.now(UTC)
    p = tmp_path / "engine"
    key = os.urandom(32)
    db = SQLiteStore(p, key, ttl=10, clock=lambda: t, create=True)
    engine = MemoryEngine(db, Policy(True))
    d = delivery()
    m = create(engine, d)
    db.close()
    assert engine.get_memory(A, m)["error"] == "STORAGE_UNAVAILABLE"
    db = SQLiteStore(p, key, ttl=60, clock=lambda: t)
    engine = MemoryEngine(db, Policy(True))
    assert engine.process_event(A, d)["status"] == "MEMORY_ALREADY_EXISTS"
    t += timedelta(seconds=10)
    assert engine.get_memory(A, m)["error"] == "NOT_FOUND"
    assert engine.process_event(A, d)["error"] == "ERASED"
    assert db.health() == "AVAILABLE"

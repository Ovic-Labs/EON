import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace

from eon_ems.intelligence import Intelligence
from eon_ems.storage import SQLiteStore
from eon_ems.storage.migrations import migrate
from eon_ems.storage.vault import Vault

from .helpers import OPT, A, add, category, value


def test_migrate_and_plan(tmp_path):
    p = tmp_path / "old"
    key = os.urandom(32)
    with closing(sqlite3.connect(p)) as c:
        c.execute("BEGIN IMMEDIATE")
        migrate(c, Vault(key).id, fresh=True, target=3)
        c.execute("INSERT INTO policies VALUES(86400)")
        c.commit()
        c.execute("BEGIN IMMEDIATE")
        migrate(c, Vault(key).id)
        c.rollback()
        assert c.execute("PRAGMA user_version").fetchone()[0] == 3
        assert not c.execute(
            "SELECT 1 FROM sqlite_master WHERE name='insights'"
        ).fetchone()
    store = SQLiteStore(p, key, ttl=600)
    assert store.health() == "AVAILABLE"
    with closing(sqlite3.connect(p)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 4
        assert c.execute("SELECT id FROM policies").fetchone()[0] == 86400
        for stmt, index in [
            (
                "SELECT m.id FROM events e INDEXED BY scoped_history JOIN memories m ON m.event=e.id JOIN core_records r ON r.id=m.id WHERE e.scope='x' AND e.state='ACTIVE' AND e.occurred>='a' AND e.occurred<'z' ORDER BY e.occurred,e.id LIMIT 32",
                "scoped_history",
            ),
            ("SELECT item FROM insight_evidence WHERE memory='id'", "by_support"),
            (
                "SELECT id FROM insights WHERE partition='scope' AND kind='association' AND id>'a' ORDER BY id LIMIT 5",
                "by_insight_page",
            ),
        ]:
            assert any(index in r[3] for r in c.execute("EXPLAIN QUERY PLAN " + stmt))
    store.close()


def test_transaction_recovery(host):
    core, i, _ = host
    p = core.store._path
    a, b = add(core), add(core, 1)
    with closing(sqlite3.connect(p)) as c:
        c.execute(
            "CREATE TRIGGER reject BEFORE INSERT ON insight_versions BEGIN SELECT RAISE(ABORT,'injected'); END"
        )
        assert i.create_memory_association(a, b)["error"] == "INTEGRITY_ERROR"
        for table in ("insights", "insight_evidence", "insight_versions"):
            assert not c.execute("SELECT * FROM " + table).fetchall()
        c.execute("DROP TRIGGER reject")
    moved = p.with_suffix(".offline")
    p.rename(moved)
    assert i.rank_relevant_memories()["error"] == "STORAGE_UNAVAILABLE"
    moved.rename(p)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: i.create_memory_association(a, b), range(2)))
        assert sum(x["status"] == "OK" for x in results) == 1
        key = next(x["result"]["id"] for x in results if x["status"] == "OK")
        results = list(
            pool.map(lambda _: i.update_association_status(key, 1, "ACTIVE"), range(2))
        )
        assert {x["error"] for x in results} == {None, "VERSION_CONFLICT"}
    with closing(sqlite3.connect(p)) as c:
        c.execute("UPDATE insight_versions SET payload=randomblob(64)")
        c.commit()
    assert i.get_memory_associations(a)["error"] == "INTEGRITY_ERROR"
    assert i.metrics()["database_errors"] >= 3


def test_boundaries(host):
    core, i, _ = host
    for n in range(4):
        add(core, n)
    small = Intelligence(core, A, replace(OPT, cap=3))
    assert small.rank_relevant_memories()["error"] == "RANGE_TOO_WIDE"
    assert len(value(small.reconstruct_context(limit=2))["records"]) == 2
    assert i.reconstruct_context(start="invalid")["error"] == "INVALID_TIME"
    assert i.metrics()["temporal_ordering_failures"] == 1
    for payload in [
        b"{}",
        b"null",
        b"x" * 32769,
        b'{"op":"a","op":"a"}',
        b'{"version":"intelligence-1","op":"history","params":{},"grant":{}}',
        b'{"version":"intelligence-1","op":"rank_relevant_memories","params":{"limit":"50"}}',
    ]:
        assert json.loads(i.handle(payload))["error"] == "INVALID_REQUEST"
    assert i.call("memory_not_real")["error"] == "INVALID_REQUEST"
    assert (
        i.call("reconstruct_context", session_id="x" * 35000)["error"]
        == "REQUEST_TOO_LARGE"
    )


def test_incremental_and_rolling(host):
    core, i, t = host
    a, b = add(core), add(core, 1)
    cat = category(core, a)
    pat = value(
        i.detect_observation_patterns("window", cat, minimum=2, window="session")
    )
    assert pat["observation_count"] == 2
    add(core, 2)
    assert value(i.recalculate_pattern(pat["id"]))["version"] == 2
    assert i.metrics()["qualifications_reused"] == 2
    t[0] = t[0].replace(second=10)
    assert value(i.get_pattern_evidence(pat["id"]))["qualification"] == "STALE"
    current = value(i.recalculate_pattern(pat["id"]))
    assert current["qualification"] == "BELOW_THRESHOLD" and current["memory_ids"] == []
    assert value(core.get_memory(A, b))["version"] == 1


def test_early_restriction(host):
    core, i, _ = host
    a, b = add(core), add(core, 1)
    k = value(i.create_memory_association(a, b))["id"]
    value(i.update_association_status(k, 1, "INVALIDATED"))
    assert i.rank_relevant_memories(association_id=k)["error"] == "STALE_EVIDENCE"
    assert i.find_association_candidates(a, limit=0)["error"] == "INVALID_REQUEST"
    assert i.get_memories_by_time_window("missing")["error"] == "INVALID_REQUEST"
    assert i.reconstruct_context(episode_id="a" * 32)["error"] == "NOT_FOUND"
    assert i.find_consolidation_candidates([a, a])["error"] == "INVALID_REQUEST"

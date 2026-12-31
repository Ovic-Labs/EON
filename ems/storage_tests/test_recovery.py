"""Interrupted cleanup, negative protocol and policy checks."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event
from time import sleep

import pytest
from eon_ems.storage import Intake, SQLiteStore, StorageError, StorageService

from ems.tests.test_ems import CTX

from .test_storage import A, delivery


def test_rpc(setup):
    db, *_ = setup
    service = StorageService(db)
    for raw in [
        b"{}",
        b'{"op": "list", "op":"get"}',
        b"not json",
        b'{"version":"1","op":"get","id":42}',
        b'{"version":"1","op":"list","grant":true}',
    ]:
        assert json.loads(service.handle(A, raw))["error"] == "INVALID_REQUEST"
    raw = json.dumps(
        dict(version="1", op="list", limit=1, cursor=None, start=None, end=None)
    ).encode()
    assert (
        json.loads(service.handle(replace(A, read=False), raw))["error"]
        == "EMS_PERMISSION_DENIED"
    )


def test_restart_deletion(setup):
    db, path, key = setup
    eid = Intake(db).ingest(A, delivery())["event_id"]
    rid = db.request_deletion(A, eid)
    assert db.schedule_deletion(A, rid) == "SCHEDULED"
    db.close()
    db = SQLiteStore(path, key, ttl=600)
    assert db.pending_deletions(A) == [rid]
    assert not db.list_events(A)["events"]
    assert db.execute_deletion(A, rid) == "COMPLETED"
    assert not db.pending_deletions(A)


def test_maintenance(setup):
    _, path, key = setup
    clock = datetime.now(UTC)
    db = SQLiteStore(path, key, ttl=1, clock=lambda: clock)
    Intake(db, lambda: clock).ingest(A, delivery())
    clock += timedelta(seconds=2)
    before = db.usage()["transactions"]
    stop = Event()
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(db.run_retention, stop)
        try:
            for _ in range(200):
                if db.usage()["transactions"] > before:
                    break
                sleep(0.01)
            assert db.usage()["transactions"] > before
        finally:
            stop.set()
        task.result()
    assert db.audit(A)[0]["action"] == "EXPIRED"


def test_conflicting_session(setup):
    db, *_ = setup
    d = replace(delivery(), session_start=datetime(2019, 1, 1, tzinfo=UTC))
    r = Intake(db).ingest(A, d)
    with pytest.raises(StorageError, match="SESSION_CONFLICT"):
        Intake(db).ingest(A, delivery())
    with pytest.raises(StorageError, match="SOURCE_CONFLICT"):
        Intake(db).ingest(A, replace(d, context={**CTX, "sequence": 3}))
    with pytest.raises(StorageError):
        db.create_episode(A, [r["event_id"]] * 2, "tag")
    with pytest.raises(StorageError):
        db.create_episode(A, [r["event_id"]], "bad tag")
    assert db.verify(A, r["event_id"])


def test_invalid_setup(setup):
    db, path, key = setup
    with pytest.raises(StorageError, match="ALREADY_EXISTS"):
        SQLiteStore(path, key, ttl=10, create=True)
    for ttl in (0, True, -1, 32000000):
        with pytest.raises(StorageError):
            SQLiteStore(path, key, ttl=ttl)
    assert db.health() == "AVAILABLE"


def test_temporal_indexes(setup):
    import sqlite3
    from contextlib import closing

    db, path, _ = setup
    Intake(db).ingest(A, delivery())
    with closing(sqlite3.connect(path)) as c:
        indexes = {r[1] for r in c.execute("PRAGMA index_list(events)")}
        assert {
            "by_session",
            "by_interaction",
            "by_source",
            "by_occurrence",
            "by_lifecycle",
            "by_creation",
            "by_expiry",
            "by_ingested",
            "by_processed",
            "by_updated",
        } <= indexes
        plans = [
            r[3]
            for r in c.execute(
                "EXPLAIN QUERY PLAN SELECT id FROM events WHERE expires<=?",
                ("2020-01-01T00:00:00Z",),
            )
        ]
        assert any("by_expiry" in line for line in plans)

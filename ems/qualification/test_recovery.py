"""Crash and recovery exercises on private, on-disk SQLite stores."""

import secrets
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace

import pytest
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.public import APIError, EMSClient
from eon_ems.public.service import Service
from eon_ems.storage import SQLiteStore, StorageError

from ems.api_tests.helpers import host, principal, running
from ems.api_tests.test_api import send
from ems.storage_tests.test_storage import delivery


@contextmanager
def api(db, p):
    service = Service(MemoryEngine(db, Policy(True)))
    with running(service, [p]) as server:
        yield EMSClient(f"http://127.0.0.1:{server.server_port}", p.token)


def test_crash_during_erasure(tmp_path):
    path = tmp_path / "events"
    key = secrets.token_bytes(32)
    op = principal("ops", "OPERATOR")
    with closing(SQLiteStore(path, key, ttl=900, create=True)) as db, api(db, op) as c:
        mid = send(c)["data"]["memory_id"]
        receipt = c.call("request_deletion", memory_id=mid)
        rid = receipt["deletion_id"]
        db.schedule_deletion(op.access, rid)
        db._advance(op.access, rid, "EXECUTING", ("SCHEDULED",))
    # Terminate inside the actual purge, after SQLite has spilled dirty pages.
    child = """
import os,sys
from pathlib import Path
from eon_ems.storage import SQLiteStore
db=SQLiteStore(Path(sys.argv[1]),sys.stdin.buffer.read(),ttl=900)
def crash(c,t):
    c.execute('PRAGMA cache_size=1')
    event=c.execute("SELECT event FROM deletions WHERE state='EXECUTING'").fetchone()[0]
    db._purge(c,t,event,"COMPLETED")
    assert not c.execute("SELECT id FROM events").fetchall()
    os._exit(37)
db._run(crash)
"""
    result = subprocess.run(
        [sys.executable, "-c", child, str(path)], input=key, timeout=15
    )
    assert result.returncode == 37
    start = time.perf_counter()
    with closing(SQLiteStore(path, key, ttl=900)) as db, api(db, op) as c:
        assert db.health() == "AVAILABLE"
        assert db.pending_deletions(op.access) == [rid]
        with pytest.raises(APIError, match="EMS_MEMORY_NOT_FOUND"):
            c.get_memory(mid)
        retry = c.call("request_deletion", memory_id=mid)
        assert retry == dict(deletion_id=rid, status="EXECUTING")
        for _ in range(2):
            assert c.call("execute_deletion", deletion_id=rid)["status"] == "COMPLETED"
        assert list(c.memories()) == []
        assert not db.pending_deletions(op.access)
        actions = [x["action"] for x in db.audit(replace(op.access, audit=True))]
        assert actions.count("COMPLETED") == actions.count("REQUESTED") == 1
        print(
            f"Reopen, verify, retry, erase and audit {(time.perf_counter() - start) * 1000:.2f} ms"
        )


def test_authenticated_restore_with_erasure(tmp_path):
    key = secrets.token_bytes(32)
    p = principal("ops", "OPERATOR")
    archive, target = tmp_path / "snapshot", tmp_path / "restored"
    with (
        closing(SQLiteStore(tmp_path / "live", key, ttl=900, create=True)) as db,
        api(db, p) as c,
    ):
        lost, keep = [send(c)["data"]["memory_id"] for _ in range(2)]
        erased = c.get_memory(lost)["evidence_reference"]
        ep = c.call("create_episode", ids=[lost, keep], tag="case")["id"]
        c.call("create_memory_association", source=lost, target=keep)
        assert (
            c.call("get_memory_associations", memory_id=keep)["items"]
            or c.call("get_memory_associations", memory_id=lost)["items"]
        )
        db.backup(archive)
        rid = c.call("request_deletion", memory_id=lost)["deletion_id"]
        c.call("execute_deletion", deletion_id=rid)
    corrupt = tmp_path / "damaged"
    corrupt.write_bytes(archive.read_bytes()[:-1])
    for src, k in [(corrupt, key), (archive, secrets.token_bytes(32))]:
        with pytest.raises(StorageError, match="INVALID_BACKUP"):
            SQLiteStore.restore(src, target, k, ttl=900, erased_event_ids=[erased])
        assert not target.exists()
    start = time.perf_counter()
    with closing(
        SQLiteStore.restore(archive, target, key, ttl=900, erased_event_ids=[erased])
    ) as db:
        print(
            f"Restore {archive.stat().st_size} bytes and reconcile {(time.perf_counter() - start) * 1000:.2f} ms"
        )
        with api(db, p) as c:
            assert [m["memory_id"] for m in c.memories()] == [keep]
            assert c.get_memory(keep)["episode_ids"] == []
            for name, args in [
                ("get_memory", dict(memory_id=lost)),
                ("get_episode", dict(episode_id=ep)),
            ]:
                with pytest.raises(APIError) as ex:
                    c.call(name, **args)
                assert ex.value.status == 404
        with closing(sqlite3.connect(target)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM insights").fetchone() == (0,)
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()


@pytest.mark.parametrize(
    "table,column",
    [("events", "body"), ("core_history", "entry"), ("insight_versions", "payload")],
)
def test_corruption_blocks_snapshot(tmp_path, table, column):
    with host() as (c, _, s, _):
        ids = [send(c)["data"]["memory_id"] for _ in range(2)]
        c.call("create_memory_association", source=ids[0], target=ids[1])
        db = s.service.core.store
        out = tmp_path / "snapshot"
        with closing(sqlite3.connect(db._path)) as conn:
            assert conn.execute(f"UPDATE {table} SET {column}=zeroblob(48)").rowcount
            conn.commit()
        with pytest.raises(StorageError, match="INTEGRITY_ERROR"):
            db.backup(out)
        assert not out.exists()


def test_duplicate_race_revision_and_scope():
    with host() as (c, clients, s, _), ThreadPoolExecutor(8) as pool:
        d = delivery()
        replies = list(pool.map(lambda _: send(c, d)["data"], range(12)))
        assert len({r["memory_id"] for r in replies}) == 1
        assert (
            sum(r["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY" for r in replies) == 1
        )
        mid = replies[0]["memory_id"]

        def update(i):
            try:
                c.call("update_memory", memory_id=mid, expected=1, tag=f"tag{i}")
                return "updated"
            except APIError as e:
                return e.code

        results = list(pool.map(update, range(8)))
        assert (
            results.count("updated") == 1
            and results.count("EMS_CONFLICT_DETECTED") == 7
        )
        receipts = list(
            pool.map(
                lambda _: c.call("request_deletion", memory_id=mid)["deletion_id"],
                range(8),
            )
        )
        assert len(set(receipts)) == 1
        with pytest.raises(APIError, match="EMS_MEMORY_NOT_FOUND"):
            clients["foreign"].call("request_deletion", memory_id=mid)
        with pytest.raises(APIError, match="EMS_PERMISSION_DENIED"):
            clients["READER"].call("request_deletion", memory_id=mid)
        assert not list(c.memories())
        assert not s.service.core.store.usage()["queue_timeouts"]


def test_missing_migration_record():
    with host() as (c, _, s, _):
        db = s.service.core.store
        with closing(sqlite3.connect(db._path)) as conn:
            conn.execute("DELETE FROM migrations")
            conn.commit()
        assert db.health() == "INTEGRITY_ERROR"
        with pytest.raises(APIError) as error:
            c.call("health/ready")
        assert error.value.status == 503


def test_queue_timeout_releases_ticket(tmp_path):
    from threading import Event

    with closing(
        SQLiteStore(
            tmp_path / "db",
            secrets.token_bytes(32),
            ttl=900,
            create=True,
            timeout_ms=25,
        )
    ) as db:
        entered, release = Event(), Event()

        def hold(c, t):
            entered.set()
            assert release.wait(5)

        with ThreadPoolExecutor(1) as pool:
            worker = pool.submit(db._run, hold)
            try:
                assert entered.wait(2)
                assert db.health() == "STORAGE_BUSY"
                assert db.usage()["queue_timeouts"] == 1
            finally:
                release.set()
            worker.result()
        assert db.health() == "AVAILABLE" and db.usage()["active"] == 0


def test_stale_snapshot_with_corruption_never_published(tmp_path):
    key = secrets.token_bytes(32)
    archive, target = tmp_path / "old", tmp_path / "recovered"
    with (
        closing(SQLiteStore(tmp_path / "live", key, ttl=900, create=True)) as db,
        api(db, principal("ops", "OPERATOR")) as c,
    ):
        send(c)

        # Reproduce the pre-qualification backup path on a damaged private copy.
        def old_snapshot(conn, t):
            conn.execute("UPDATE core_records SET body=zeroblob(48)")
            return db._v.seal("backup:v1", conn.serialize())

        archive.write_bytes(db._run(old_snapshot))
    with pytest.raises(StorageError, match="INTEGRITY_ERROR"):
        SQLiteStore.restore(archive, target, key, ttl=900, erased_event_ids=[])
    assert not target.exists()

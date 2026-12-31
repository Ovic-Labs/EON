"""On-disk engineering tests reuse Phase 1 preview contract fixtures."""

import os
import sqlite3 as sql
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from uuid import uuid4

import pytest
from eon_ems import verify_source
from eon_ems.storage import Access, Delivery, Intake, SQLiteStore, StorageError
from eon_ems.storage.migrations import migrate
from eon_ems.storage.vault import Vault

from ems.tests.test_ems import AUTH, CTX, encode, single

A = Access(
    AUTH, read=True, write=True, review=True, diagnostics=True, delete=True, audit=True
)


def delivery(data=None):
    if data is None:
        data = single()
        data["id"] = uuid4().hex
    data["estimate"]["timestamp"] = "2020-01-02T03:00:00+03:00"
    return Delivery(encode(data), CTX, "0.1.0")


def test_ddl_recovery(tmp_path):
    path = tmp_path / "previous"
    key = os.urandom(32)
    with closing(sql.connect(path)) as c:
        c.execute("BEGIN IMMEDIATE")
        migrate(c, Vault(key).id, fresh=True, target=1)
        c.execute("INSERT INTO policies VALUES(30)")
        c.commit()
        c.execute("BEGIN IMMEDIATE")
        migrate(c, Vault(key).id)
        c.rollback()
        assert c.execute("PRAGMA user_version").fetchone()[0] == 1
        c.execute("BEGIN IMMEDIATE")
        migrate(c, Vault(key).id, target=2)
        c.commit()
        assert c.execute("PRAGMA user_version").fetchone()[0] == 2
        assert c.execute("SELECT * FROM policies").fetchone()[0] == 30
        c.execute("BEGIN IMMEDIATE")
        migrate(c, Vault(key).id, target=3)
        c.commit()
        assert c.execute("PRAGMA user_version").fetchone()[0] == 3
        assert c.execute("SELECT * FROM policies").fetchone()[0] == 30
    db = SQLiteStore(path, key, ttl=60)
    assert db.health() == "AVAILABLE"
    with closing(sql.connect(path)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 4
        assert c.execute("SELECT * FROM policies").fetchone()[0] == 30
        c.execute("PRAGMA foreign_keys=ON")
        with pytest.raises(sql.IntegrityError):
            c.execute("INSERT INTO policies VALUES(30)")
        with pytest.raises(sql.IntegrityError):
            c.execute("INSERT INTO provenance VALUES('bad',X'00')")
        c.execute("UPDATE migrations SET digest='broken'")
        c.commit()
    assert db.health() == "INTEGRITY_ERROR"
    with pytest.raises(StorageError):
        SQLiteStore(path, key, ttl=1)


def test_process_restart(setup):
    db, path, key = setup
    raw = delivery()
    rec = Intake(db).ingest(A, raw)
    db.close()
    code = """
import sys
from pathlib import Path
from eon_ems.storage import Access,SQLiteStore
from eon_ems import Grant
db=SQLiteStore(Path(sys.argv[1]),sys.stdin.buffer.read(),ttl=600)
a=Access(Grant('local','one',True,True),read=True)
assert db.verify(a,sys.argv[2])
assert db.get_event(a,sys.argv[2])['correlation_id']==sys.argv[3]
"""
    import json

    subprocess.run(
        [
            sys.executable,
            "-c",
            code,
            str(path),
            rec["event_id"],
            json.loads(raw.response)["id"],
        ],
        input=key,
        check=True,
        timeout=40,
    )
    assert db.health() == "STORAGE_UNAVAILABLE"
    with pytest.raises(StorageError):
        SQLiteStore(path, os.urandom(32), ttl=60)
    db = SQLiteStore(path, key, ttl=60)
    assert Intake(db).ingest(A, raw)["status"] == "DUPLICATE"


def test_duplicates_and_atomicity(setup):
    db, path, key = setup
    receipt = delivery()
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: Intake(db).ingest(A, receipt), range(8)))
    assert sum(r["status"] == "STORED" for r in replies) == 1
    assert len({r["event_id"] for r in replies}) == 1
    with pytest.raises(StorageError, match="SOURCE_CONFLICT"):
        Intake(db).batch(
            A, [delivery(), replace(receipt, response=receipt.response + b" ")]
        )
    assert len(db.list_events(A)["events"]) == 1
    with closing(sql.connect(path)) as c:
        c.execute("BEGIN IMMEDIATE")
        with pytest.raises(StorageError, match="STORAGE_BUSY"):
            Intake(db).ingest(A, delivery())
        c.rollback()
    assert Intake(db).ingest(A, delivery())["status"] == "STORED"


def test_loss(setup):
    db, path, key = setup
    new = path.with_suffix(".moved")
    path.rename(new)
    assert db.health() == "STORAGE_UNAVAILABLE"
    with pytest.raises(StorageError, match="STORAGE_UNAVAILABLE"):
        Intake(db).ingest(A, delivery())
    assert not path.exists()
    new.rename(path)
    assert db.health() == "AVAILABLE"


def test_projection_and_lifecycle(setup):
    db, path, key = setup
    source = single()
    source["media"]["vision"]["raw"] = "PRIVATE_MEDIA_MARKER"
    d = delivery(source)
    r = Intake(db).ingest(A, d)
    eid = r["event_id"]
    assert db.metadata(A, eid)["original_timestamp"].endswith("+03:00")
    e = db.get_event(A, eid)
    assert verify_source(e, d.response, AUTH)
    assert (
        e["observations"][0]["scores"]
        == source["estimate"]["modalities"]["vision"]["evidence"][0]["scores"]
    )
    assert db.get_context(A, eid) == CTX
    assert db.get_provenance(A, eid) == e["provenance"]
    assert db.get_memory(A, r["memory_id"])["category"] == "REVIEW"
    assert db.lifecycle(A, eid)[-1]["state"] == "ACTIVE"
    assert b"PRIVATE_MEDIA_MARKER" not in encode(e)
    for secret in (
        b"PRIVATE_MEDIA_MARKER",
        key,
        source["id"].encode(),
        e["observations"][0]["model_id"].encode(),
    ):
        assert secret not in path.read_bytes()
    assert Intake(db).ingest(replace(A, review=False), delivery())["memory_id"] is None


def test_episodes_deletion(setup):
    db, path, key = setup
    d = delivery()
    ids = [r["event_id"] for r in Intake(db).batch(A, [d, delivery()])]
    ep = db.create_episode(A, ids, "segment")
    db.update_episode(A, ep, "updated")
    assert db.get_episode(A, ep)["tag"] == "updated"
    assert db.get_episode(A, ep)["context_refs"] == sorted(ids)
    rid = db.request_deletion(A, ids[0])
    assert db.request_deletion(A, ids[0]) == rid
    assert db.deletion_status(A, rid) == "REQUESTED"
    with pytest.raises(StorageError, match="NOT_FOUND"):
        db.get_episode(A, ep)
    assert db.schedule_deletion(A, rid) == "SCHEDULED"
    with closing(sql.connect(path)) as c:
        c.execute(
            "CREATE TRIGGER stop BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'private'); END"
        )
        with pytest.raises(StorageError, match="INTEGRITY_ERROR"):
            db.execute_deletion(A, rid)
        assert db.deletion_status(A, rid) == "FAILED"
        assert c.execute("SELECT count(*) FROM events").fetchone()[0] == 2
        c.execute("DROP TRIGGER stop")
    assert db.execute_deletion(A, rid) == "COMPLETED"
    assert db.execute_deletion(A, rid) == "COMPLETED"
    with pytest.raises(StorageError, match="ERASED"):
        Intake(db).ingest(A, d)
    assert "EXECUTING" in [r["action"] for r in db.audit(A)]
    assert db.get_event(A, ids[1])
    with closing(sql.connect(path)) as c:
        assert not c.execute("SELECT id FROM episodes").fetchone()
        assert not c.execute("PRAGMA foreign_key_check").fetchall()

import sqlite3 as sql
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep

import pytest
from eon_ems import Grant
from eon_ems.storage import Intake, SQLiteStore, StorageError

from ems.tests.test_ems import CTX, replay, single

from .test_storage import A, delivery


def test_expire_and_backup(setup, tmp_path):
    _, _, key = setup
    t = datetime(2022, 1, 1, tzinfo=UTC)
    path = tmp_path / "clock.db"
    db = SQLiteStore(path, key, create=True, ttl=2, clock=lambda: t)
    r = Intake(db, lambda: t).ingest(A, delivery())
    rid = db.request_deletion(A, r["event_id"])
    t += timedelta(seconds=2)
    db.maintain()
    assert db.deletion_status(A, rid) == "COMPLETED"
    assert db.list_events(A)["events"] == []
    with closing(sql.connect(path)) as c:
        for table in (
            "events",
            "sessions",
            "memories",
            "contexts",
            "provenance",
            "source_refs",
            "lifecycle",
        ):
            assert not c.execute("SELECT * FROM " + table).fetchall()
    t += timedelta(seconds=2)
    assert not db.audit(A)
    Intake(db, lambda: t).ingest(A, delivery())
    db.backup(tmp_path / "expired")
    restored = SQLiteStore.restore(
        tmp_path / "expired", tmp_path / "new", key, ttl=120, erased_event_ids=[]
    )
    assert not restored.list_events(A)["events"]


def test_backup_integrity(setup, tmp_path):
    db, path, key = setup
    eid = Intake(db).ingest(A, delivery())["event_id"]
    dest = tmp_path / "archive"
    db.backup(dest)
    assert b"SQLite" not in dest.read_bytes()[:16]
    new = SQLiteStore.restore(
        dest, tmp_path / "restore", key, ttl=600, erased_event_ids=[]
    )
    assert new.verify(A, eid)
    sanitized = SQLiteStore.restore(
        dest, tmp_path / "sanitized", key, ttl=600, erased_event_ids=[eid]
    )
    assert sanitized.list_events(A)["events"] == []
    with pytest.raises(StorageError):
        db.backup(dest)
    with pytest.raises(StorageError):
        SQLiteStore.restore(dest, path, key, ttl=600, erased_event_ids=[])
    dest.write_bytes(dest.read_bytes()[:-1])
    with pytest.raises(StorageError, match="INVALID_BACKUP"):
        SQLiteStore.restore(dest, tmp_path / "other", key, ttl=600, erased_event_ids=[])
    with closing(sql.connect(path)) as c:
        c.execute("UPDATE provenance SET body=randomblob(100)")
        c.commit()
    with pytest.raises(StorageError, match="INTEGRITY_ERROR"):
        db.verify(A, eid)


def test_access_and_query(setup, capsys):
    db, path, key = setup
    rec = Intake(db).batch(A, [delivery() for _ in range(3)])
    eid = rec[0]["event_id"]
    page = db.list_events(A, limit=2)
    second = db.list_events(A, cursor=page["next_cursor"])
    assert len(page["events"]) == 2 and len(second["events"]) == 1
    assert len({e["event_id"] for e in page["events"] + second["events"]}) == 3
    assert not second["next_cursor"]
    assert (
        len(
            db.list_events(
                A,
                start="2020-01-02T00:00:00Z",
                end="2020-01-02T00:00:01Z",
                engine="ERS",
            )["events"]
        )
        == 3
    )
    assert not db.list_events(A, end="2020-01-02T00:00:00Z")["events"]
    assert len(db.list_events(A, time_field="created", state="ACTIVE")["events"]) == 3
    for opts in (
        dict(limit=True),
        dict(limit=101),
        dict(cursor="bad"),
        dict(start="yesterday"),
        dict(time_field="id;"),
        dict(engine="x"),
        dict(state="all"),
    ):
        with pytest.raises(StorageError):
            db.list_events(A, **opts)
    for g in (
        Grant("other", "one", True, True),
        Grant("local", "different", True, True),
    ):
        other = replace(A, grant=g)
        assert not db.list_events(other)["events"]
        for fn in (db.get_event, db.request_deletion, db.get_context):
            with pytest.raises(StorageError, match="NOT_FOUND"):
                fn(other, eid)
        with pytest.raises(StorageError, match="EMS_PERMISSION_DENIED"):
            Intake(db).ingest(other, delivery())
    with pytest.raises(StorageError, match="EMS_PERMISSION_DENIED"):
        db.get_event(replace(A, read=False), eid)
    with pytest.raises(StorageError, match="EMS_PERMISSION_DENIED"):
        Intake(db).ingest(
            replace(A, grant=Grant("local", "one", False, True)), delivery()
        )

    def fail():
        raise RuntimeError("private")

    with pytest.raises(StorageError, match="EMS_ERS_CONNECTION_ERROR") as err:
        Intake(db).ingest(A, replace(delivery(), response=fail))
    assert "private" not in str(err.value)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    "status,reason",
    [
        ("ABSTAINED", "LOW_SCORE"),
        ("INSUFFICIENT_EVIDENCE", "NO_FACE_DETECTED"),
        ("MODEL_UNAVAILABLE", "ARTIFACT_MISSING"),
        ("MODALITY_UNAVAILABLE", "DISABLED"),
        ("PROCESSING_ERROR", "INVALID_NETWORK_OUTPUT"),
    ],
)
def test_diagnostic(setup, status, reason):
    db, *_ = setup
    d = single()
    e = d["estimate"]
    e["modalities"]["vision"].update(status=status, reason=reason, evidence=[])
    e["status"] = status
    e["estimated_signals"]["category"] = None
    e["fusion"]["used"] = []
    d["execution"] = "NO_FUSION"
    with pytest.raises(StorageError):
        Intake(db).ingest(replace(A, diagnostics=False), delivery(d))
    r = Intake(db).ingest(A, delivery(d))
    assert r["memory_id"] is None and r["disposition"] == status


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(schema_version="2"),
        lambda d: d.update(requested=["biosignal"]),
        lambda d: d.pop("config_sha256"),
        lambda d: d.update(input_sha256={}),
        lambda d: d.update(model_artifact_sha256={}),
        lambda d: d.update(id=""),
        lambda d: d["estimate"]["modalities"]["vision"]["evidence"][0].update(
            scores={"x": 2}
        ),
    ],
)
def test_invalid(setup, change):
    db, *_ = setup
    d = single()
    change(d)
    with pytest.raises(StorageError):
        Intake(db).ingest(A, delivery(d))
    assert not db.list_events(A)["events"]


def test_invalid_time_context(setup):
    db, *_ = setup
    d = delivery()
    for bad in (
        replace(d, response=d.response.replace(b"2020-01", b"2020-13")),
        replace(d, context={**CTX, "related_event_ids": ["a" * 32]}),
        replace(d, ers_version=""),
        replace(d, session_start=datetime.now(UTC)),
    ):
        with pytest.raises(StorageError):
            Intake(db).ingest(A, bad)


def test_replay_and_transient_retry(setup):
    db, path, _ = setup
    d = delivery(replay())
    with closing(sql.connect(path)) as c, ThreadPoolExecutor(1) as pool:
        c.execute("BEGIN IMMEDIATE")
        pending = pool.submit(db.health)
        for _ in range(100):
            if db.usage()["retries"]:
                break
            sleep(0.005)
        c.rollback()
        assert pending.result() == "AVAILABLE" and db.usage()["retries"] >= 1
        eid = Intake(db).ingest(A, d)["event_id"]
    assert len(db.get_event(A, eid)["observations"]) >= 3

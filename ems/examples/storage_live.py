"""Local HTTP verification with generated speech and an ephemeral, on-disk database."""

import json
import os
import wave
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from eon_ems import Context, Grant, verify_source
from eon_ems.storage import Access, Delivery, Intake, SQLiteStore
from live import ROOT, call


def main() -> None:
    health = json.loads(call())
    assert health["protocol"] == "preview-v1"
    ctx = Context(
        schema_version="1.0.0",
        session_id="engineering",
        interaction_id="speech",
        sequence=1,
        environment="APPLICATION",
        application_tag=None,
        related_event_ids=[],
    )
    a = Access(
        Grant("engineering", "speech", True, True),
        read=True,
        write=True,
        review=True,
        diagnostics=True,
        delete=True,
    )
    key = os.urandom(32)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.db"
        db = SQLiteStore(path, key, create=True, ttl=120)
        raw = call({"audio": (ROOT / "build/ers-speech.wav").read_bytes()})
        d = Delivery(raw, ctx, health["version"])
        receipt = Intake(db).ingest(a, d)
        assert receipt["status"] == "STORED"
        db.close()
        db = SQLiteStore(path, key, ttl=120)
        eid = receipt["event_id"]
        event = db.get_event(a, eid)
        assert verify_source(event, raw, a.grant) and db.verify(a, eid)
        assert Intake(db).ingest(a, d)["status"] == "DUPLICATE"
        audio = next(o for o in event["observations"] if o["modality"] == "audio")
        print(
            "ERS",
            health["version"],
            event["correlation_id"],
            audio["model_id"],
            audio["model_version"],
            audio["qualification"],
            audio["status"],
            event["disposition"],
            "review",
            bool(receipt["memory_id"]),
        )
        if receipt["memory_id"]:
            assert db.get_memory(a, receipt["memory_id"])["category"] == "REVIEW"
        silent = BytesIO()
        with wave.open(silent, "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            stream.writeframes(bytes(32000))
        ctx["sequence"] = 2
        diagnostic = call({"audio": silent.getvalue()})
        second = Intake(db).ingest(a, Delivery(diagnostic, ctx, health["version"]))
        assert (
            second["memory_id"] is None
            and second["disposition"] == "INSUFFICIENT_EVIDENCE"
        )
        sid = second["event_id"]
        assert verify_source(db.get_event(a, sid), diagnostic, a.grant)
        print("Silence", second["disposition"], "no memory, source matched")
        episode = db.create_episode(a, [eid, sid], "audio_check")
        assert len(db.get_episode(a, episode)["event_refs"]) == 2
        assert db.execute_deletion(a, db.request_deletion(a, sid)) == "COMPLETED"
        rid = db.request_deletion(a, eid)
        assert db.execute_deletion(a, rid) == "COMPLETED"
        assert db.list_events(a)["events"] == []
        print(
            "Stored, reopened, source matched, duplicate suppressed, deleted.",
            db.health(),
        )
        db.close()


if __name__ == "__main__":
    main()

"""Opt-in loopback test using only generated audio and a temporary local store."""

import json
import os
import wave
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from eon_ems import Context, Grant, verify_source
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import Access, Delivery, SQLiteStore
from live import ROOT, call


def main() -> None:
    health = json.loads(call())
    assert health["protocol"] == "preview-v1"
    key = os.urandom(32)
    a = Access(
        Grant("verification", "audio", True, True),
        read=True,
        write=True,
        review=True,
        diagnostics=True,
        delete=True,
    )
    context = Context(
        schema_version="1.0.0",
        session_id="verification",
        interaction_id="audio",
        sequence=1,
        environment="APPLICATION",
        application_tag=None,
        related_event_ids=[],
    )
    silent = BytesIO()
    with wave.open(silent, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(32000))
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "live"
        db = SQLiteStore(path, key, create=True, ttl=180)
        engine = MemoryEngine(db, Policy(True))
        ids = []
        for index, audio in enumerate(
            [
                (ROOT / "build/ers-speech.wav").read_bytes(),
                silent.getvalue(),
                (ROOT / "build/ers-speech.wav").read_bytes(),
            ]
        ):
            context["sequence"] = index
            raw = call({"audio": audio})
            d = Delivery(raw, context, health["version"])
            reply = engine.process_event(a, d)
            decision = reply["result"]
            print(
                "ERS",
                health["version"],
                decision["source_event_id"],
                reply["status"],
                decision["reason"],
            )
            assert decision["storage"] == "STORED", reply["error"]
            event = db.get_event(a, decision["event_id"])
            assert verify_source(event, raw, a.grant)
            if index == 1:
                assert (
                    not decision["memory_id"]
                    and decision["decision"] == "INELIGIBLE_INSUFFICIENT_EVIDENCE"
                )
            else:
                assert reply["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY"
                mid = decision["memory_id"]
                record = engine.get_memory(a, mid)["result"]
                assert (
                    record["evidence"] == event
                    and record["observation_type"] == "ACOUSTIC"
                )
                assert engine.process_event(a, d)["status"] == "MEMORY_ALREADY_EXISTS"
                ids.append(mid)
        episode = engine.create_episode(a, ids, "live")["result"]
        assert (
            engine.associate_context(a, ids[0], 1, "INTERACTION", "test")["status"]
            == "OK"
        )
        db.close()
        db = SQLiteStore(path, key, ttl=180)
        engine = MemoryEngine(db)
        assert engine.get_episode(a, episode["id"])["result"]["memory_ids"] == ids
        assert engine.get_memory(a, ids[0])["result"]["version"] == 2
        for event in db.list_events(a)["events"]:
            assert (
                db.execute_deletion(a, db.request_deletion(a, event["event_id"]))
                == "COMPLETED"
            )
        assert not engine.list_memories(a)["result"]["memories"]
        assert db.health() == "AVAILABLE"
        db.close()
        print(
            "Source checks, duplicate suppression, episode, context update, reopen and erasure passed."
        )


if __name__ == "__main__":
    main()

"""Opt-in preview check with the existing public engineering derivatives only."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from eon_ems import Context, Grant, verify_source
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import Access, Delivery, SQLiteStore

from ems.examples.live import ROOT, call


def main():
    version = json.loads(call())["version"]
    media = {
        k: (ROOT / "build" / file).read_bytes()
        for k, file in [
            ("vision", "case-portrait.jpg"),
            ("video", "case-frames.webm"),
            ("audio", "ers-speech.wav"),
        ]
    }
    a = Access(
        Grant("engineering", "public", True, True),
        read=True,
        write=True,
        delete=True,
        review=True,
        diagnostics=True,
    )
    with TemporaryDirectory() as tmp:
        db = SQLiteStore(Path(tmp) / "media", os.urandom(32), create=True, ttl=300)
        engine = MemoryEngine(db, Policy(True))
        for i, channels in enumerate([["vision"], ["vision", "video"], list(media)]):
            raw = call({k: media[k] for k in channels})
            ctx = Context(
                schema_version="1.0.0",
                session_id="engineering",
                interaction_id="public",
                sequence=i,
                environment="APPLICATION",
                application_tag=None,
                related_event_ids=[],
            )
            reply = engine.process_event(a, Delivery(raw, ctx, version))
            r = reply["result"]
            print(version, channels, r["source_event_id"], reply["status"], r["reason"])
            assert r["storage"] == "STORED"
            event = db.get_event(a, r["event_id"])
            assert verify_source(event, raw, a.grant)
            assert {
                o["modality"] for o in event["observations"] if o["category"]
            } == set(channels)
            if event["conflict"] == "SIGNIFICANT_DISAGREEMENT":
                assert r["memory_id"] is None and r["decision"] == "INELIGIBLE_CONFLICT"
            else:
                memory = engine.get_memory(a, r["memory_id"])["result"]
                assert memory["evidence"] == event and set(
                    memory["source_modality"]
                ) == set(channels)
                assert memory["observation_type"] == (
                    "FACIAL_EXPRESSION" if len(channels) == 1 else "MULTIMODAL"
                )
            assert (
                db.execute_deletion(a, db.request_deletion(a, r["event_id"]))
                == "COMPLETED"
            )
        assert db.list_events(a)["events"] == []
        db.close()
        print("Live public reference event checks and cleanup passed")


if __name__ == "__main__":
    main()

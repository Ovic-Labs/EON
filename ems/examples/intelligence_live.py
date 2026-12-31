"""Opt-in ERS loopback verification on generated audio in a temporary database."""

import json
import os
import wave
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from eon_ems import Context, Grant, verify_source
from eon_ems.intelligence import Config, Intelligence
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import Access, Delivery, SQLiteStore
from live import ROOT, call


def main() -> None:
    health = json.loads(call())
    assert health["protocol"] == "preview-v1"
    a = Access(
        Grant("local", "engineering", True, True),
        read=True,
        write=True,
        review=True,
        diagnostics=True,
        delete=True,
    )
    audio = (ROOT / "build/ers-speech.wav").read_bytes()
    blank = BytesIO()
    with wave.open(blank, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        f.writeframes(bytes(32000))
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "intelligence"
        key = os.urandom(32)
        db = SQLiteStore(path, key, ttl=300, create=True)
        core = MemoryEngine(db, Policy(True))
        ids = []
        for n, media in enumerate((audio, blank.getvalue(), audio)):
            ctx = Context(
                schema_version="1.0.0",
                session_id="local",
                interaction_id="engineering",
                sequence=n,
                environment="APPLICATION",
                application_tag=None,
                related_event_ids=[],
            )
            raw = call({"audio": media})
            r = core.process_event(a, Delivery(raw, ctx, health["version"]))
            print(
                "ERS",
                health["version"],
                n,
                r["status"],
                r["result"]["reason"],
                flush=True,
            )
            e = db.get_event(a, r["result"]["event_id"])
            assert verify_source(e, raw, a.grant)
            if n == 1:
                assert (
                    r["result"]["memory_id"] is None
                    and e["disposition"] == "INSUFFICIENT_EVIDENCE"
                )
            else:
                assert r["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY"
                ids.append(r["id"])
        ep = core.create_episode(a, ids, "sample")["result"]
        config = Config(minimum=2, allow_uncertain=True, stages=("EXPERIMENTAL",))
        i = Intelligence(core, a, config)
        records = i.reconstruct_context(episode_id=ep["id"])["result"]["records"]
        assert [x["memory_id"] for x in records] == ids
        key_id = i.create_memory_association(*ids)["result"]["id"]
        assert i.update_association_status(key_id, 1, "ACTIVE")["status"] == "OK"
        pat = i.detect_observation_patterns("category", records[0]["category"])[
            "result"
        ]
        assert pat["qualification"] == "QUALIFIED" and pat["observation_count"] == 2
        db.close()
        db = SQLiteStore(path, key, ttl=300)
        i = Intelligence(MemoryEngine(db), a, config)
        ranked = i.rank_relevant_memories(pattern_id=pat["id"], association_id=key_id)[
            "result"
        ]
        assert ranked["total"] == 2 and all(
            r["uncertainty"] == "UNCERTAIN" for r in ranked["items"]
        )
        print(
            "Two deliveries of identical generated speech, one excluded silence. Episode, association, pattern, reopen, ranked evidence checks passed."
        )
        for event in db.list_events(a)["events"]:
            assert (
                db.execute_deletion(a, db.request_deletion(a, event["event_id"]))
                == "COMPLETED"
            )
        assert i.get_pattern_evidence(pat["id"])["error"] == "NOT_FOUND"
        assert (
            i.rank_relevant_memories()["result"]["total"] == 0
            and db.health() == "AVAILABLE"
        )
        print("All source events and dependent records removed. SQLite health passed.")
        db.close()


if __name__ == "__main__":
    main()

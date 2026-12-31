"""Explicit local engineering integration. Only fixed generated inputs, no devices."""

import json
import os
import wave
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from eon_ems import EMS, Context, Grant, defaults, verify_source

ROOT = Path(__file__).resolve().parents[2]
PORT = int(os.environ.get("ERS_TEST_PORT", "8765"))
ORIGIN = f"http://127.0.0.1:{PORT}"


def call(parts: dict[str, bytes] | None = None) -> bytes:
    headers = {"Origin": ORIGIN, "X-ERS": "preview-v1"}
    c = HTTPConnection("127.0.0.1", PORT, timeout=38)
    try:
        if parts:
            key = uuid4().hex
            headers.update(
                {
                    "Content-Type": "application/octet-stream",
                    "X-Request-ID": key,
                    "X-Parts": json.dumps({k: len(v) for k, v in parts.items()}),
                }
            )
            c.request("POST", "/api/infer", b"".join(parts.values()), headers)
        else:
            c.request("GET", "/api/health", headers=headers)
        r = c.getresponse()
        data = r.read(4194305)
        assert r.status == 200 and len(data) <= 4194304
        if parts:
            assert r.headers["X-Request-ID"] == key == json.loads(data)["id"]
        return data
    finally:
        c.close()


def main() -> None:
    h = json.loads(call())
    assert h["protocol"] == "preview-v1" and h["mode"] == "EXPERIMENTAL_CUES"
    assert all(m["loaded"] for m in h["models"].values())
    b = BytesIO()
    with wave.open(b, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(32000))
    audio = (ROOT / "build/ers-speech.wav").read_bytes()
    parts = {
        "vision": (ROOT / "build/case-portrait.jpg").read_bytes(),
        "audio": audio,
        "video": (ROOT / "build/case-frames.webm").read_bytes(),
    }
    cfg = defaults()
    cfg["allow_review"] = True
    engine = EMS(cfg)
    ctx = Context(
        schema_version="1.0.0",
        session_id="engineering",
        interaction_id="local",
        sequence=0,
        environment="APPLICATION",
        related_event_ids=[],
        application_tag=None,
    )
    grant = Grant("engineering", "local", True, True)
    print("Connected", h["version"], h["mode"])
    for i, (case, inputs) in enumerate(
        [
            ("audio", {"audio": audio}),
            ("silence", {"audio": b.getvalue()}),
            ("joint", parts),
        ]
    ):
        raw = call(inputs)
        ctx["sequence"] = i
        r = engine.ingest(raw, ctx, grant=grant, ers_version=h["version"])
        e = r["event"]
        assert e and verify_source(e, raw, grant), r["error"]
        assert engine.ingest(raw, ctx, grant=grant)["outcome"] == "DUPLICATE"
        if case == "audio":
            assert (
                e["status"] == "SUCCESS"
                and r["candidate"]
                and r["candidate"]["category"] == "REVIEW"
            )
            assert EMS().ingest(raw, ctx, grant=grant)["candidate"] is None
        if case == "silence":
            assert (
                r["candidate"] is None and e["disposition"] == "INSUFFICIENT_EVIDENCE"
            )
        if case == "joint":
            assert {o["modality"] for o in e["observations"] if o["category"]} == set(
                parts
            )
            if e["conflict"] == "SIGNIFICANT_DISAGREEMENT":
                assert r["candidate"] is None
        print(
            case,
            e["correlation_id"],
            e["status"],
            e["disposition"],
            len(e["observations"]),
            r["outcome"],
            "source matched, duplicate rejected",
        )


if __name__ == "__main__":
    main()

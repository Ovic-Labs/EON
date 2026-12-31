"""Capture a media-free response for an exclusively generated local request."""

import json
import sys
import uuid
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path

from tests.media.fixtures import movie, picture, waveform


def main():
    parts = {
        "vision": picture(size=(120, 80)),
        "audio": waveform(),
        "video": movie((0, 40, 200, 400)),
    }
    cues = "--cues" in sys.argv
    if cues:
        parts = {
            k: (Path("build") / name).read_bytes()
            for k, name in dict(
                vision="case-portrait.jpg",
                audio="ers-speech.wav",
                video="case-frames.webm",
            ).items()
        }
    key = uuid.uuid4().hex
    c = HTTPConnection("127.0.0.1", 8765, timeout=10)
    try:
        c.request(
            "POST",
            "/api/infer",
            b"".join(parts.values()),
            {
                "X-ERS": "preview-v1",
                "Origin": "http://127.0.0.1:8765",
                "Content-Type": "application/octet-stream",
                "X-Request-ID": key,
                "X-Parts": json.dumps({k: len(v) for k, v in parts.items()}),
            },
        )
        r = c.getresponse()
        d = json.loads(r.read())
        assert r.status == 200 and d["id"] == key and r.headers["X-Request-ID"] == key
        assert d["input_sha256"] == {k: sha256(v).hexdigest() for k, v in parts.items()}
        if cues:
            assert d["mode"] == "EXPERIMENTAL_CUES"
            assert all(
                m["status"] == "SUCCESS" for m in d["estimate"]["modalities"].values()
            )
            assert not d["estimate"]["estimated_signals"]["probabilities_validated"]
        else:
            assert d["mode"] == "SIGNAL_ANALYSIS" and d["execution"] == "NO_FUSION"
        assert all(v > 0 for v in d["transport"].values())
        print(d["estimate"]["status"], d["transport"], r.headers["Server-Timing"])
        Path(
            "tests/fixtures/ers-response.json"
            if cues
            else "tests/fixtures/signal-response.json"
        ).write_text(
            json.dumps(
                {"server_timing": r.headers["Server-Timing"], "body": d}, indent=2
            )
            + "\n",
            encoding="utf8",
        )
    finally:
        c.close()


if __name__ == "__main__":
    main()

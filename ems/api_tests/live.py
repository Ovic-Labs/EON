"""Use the existing loopback preview. Generated audio only."""

import json
import wave
from io import BytesIO

from eon_ems.storage import Delivery

from ems.examples.live import ROOT, call
from ems.tests.test_ems import CTX

from .consumers import check
from .helpers import host
from .test_api import send


def main():
    h = json.loads(call())
    assert h["protocol"] == "preview-v1"
    print("Live ERS", h["version"], "preview-v1")
    b = BytesIO()
    with wave.open(b, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        f.writeframes(bytes(32000))
    with host() as env:
        c, clients, _, _ = env
        silence = send(
            clients["ERS"], Delivery(call({"audio": b.getvalue()}), CTX, h["version"])
        )
        assert silence["data"][
            "reason"
        ] == "INELIGIBLE_INSUFFICIENT_EVIDENCE" and not list(c.memories())
        print("Silence excluded")
        raw = call({"audio": (ROOT / "build/ers-speech.wav").read_bytes()})
        d = Delivery(raw, CTX, h["version"])
        check(*env, d)


if __name__ == "__main__":
    main()

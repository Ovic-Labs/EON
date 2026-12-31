"""Compare real HTTP response fields using three local transports."""

import json
import subprocess
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4

from preview.contract import validate_measurements


def check():
    data = Path("build/case-portrait.jpg").read_bytes()
    ref = None
    for cmd in [[], ["build/consumer.exe"], ["node", "preview/consumer.mts"]]:
        key = uuid4().hex
        if cmd:
            result = json.loads(
                subprocess.check_output(cmd + [key], input=data, timeout=42)
            )
        else:
            c = HTTPConnection("127.0.0.1", 8765, timeout=38)
            try:
                c.request(
                    "POST",
                    "/api/infer",
                    data,
                    {
                        "Origin": "http://127.0.0.1:8765",
                        "X-ERS": "preview-v1",
                        "X-Parts": json.dumps({"vision": len(data)}),
                        "Content-Type": "application/octet-stream",
                        "X-Request-ID": key,
                    },
                )
                response = c.getresponse()
                assert response.status == 200, response.status
                result = json.loads(response.read())
            finally:
                c.close()
        assert result["id"] == key and result["mode"] == "EXPERIMENTAL_CUES"
        validate_measurements(result)
        assert result["input_sha256"]["vision"] == sha256(data).hexdigest()
        assert result["estimate"]["status"] == "SUCCESS"
        evidence = result["estimate"]["modalities"]["vision"]["evidence"][0]
        value = (
            result["config_sha256"],
            result["model_artifact_sha256"],
            result["media"]["vision"]["face_detection"]["boxes"],
            evidence["raw_logits"],
            evidence["prediction"],
        )
        if ref is not None:
            assert value == ref
        ref = value
        print(cmd or "python", key, result["backend_ms"], "ms", evidence["prediction"])


if __name__ == "__main__":
    check()

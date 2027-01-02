"""Real loopback contract checks. Requires preview extras and engineering inputs."""

import io
import json
import subprocess
import sys
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from uuid import uuid4

import numpy as np
import pytest
import soundfile as sf

from preview.contract import validate_measurements
from preview.server import MAX_BYTES, Engine, Server, verify_startup


@pytest.fixture
def server(tmp_path):
    e = Engine(models_dir=tmp_path)
    with Server(0, e) as srv:
        t = Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05})
        t.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            t.join()
            e.close()


def call(server, data=None, path="/api/infer", method="POST", **extra):
    key = uuid4().hex
    h = {
        "Origin": "http://" + server.host,
        "X-Request-ID": key,
        "X-ERS": "preview-v1",
        "Content-Type": "application/octet-stream",
        "X-Parts": json.dumps({"audio": len(data or b"")}),
        **extra,
    }
    c = HTTPConnection(server.host, timeout=12)
    try:
        c.request(method, path, data, h)
        r = c.getresponse()
        body = r.read()
        if method == "HEAD":
            assert not body
            return r.status, r.headers
        obj = json.loads(body)
        if r.status == 200 and method == "POST":
            assert obj["id"] == key == r.headers["X-Request-ID"]
        return r.status, obj
    finally:
        c.close()


@pytest.mark.parametrize("rid", ["0" * 31 + "b", "f" * 32, "z" * 32, "0" * 33])
def test_response_id(server, rid):
    c = HTTPConnection(server.host, timeout=12)
    try:
        c.request(
            "POST",
            "/api/infer",
            b"",
            {
                "Origin": "http://" + server.host,
                "X-ERS": "preview-v1",
                "X-Request-ID": rid,
                "Content-Type": "application/octet-stream",
                "X-Parts": '{"audio":0}',
            },
        )
        response = c.getresponse()
        body = json.loads(response.read())
        if rid in ("0" * 31 + "b", "f" * 32):
            assert response.status == 422 and body["id"] == rid
            assert response.headers.get_all("X-Request-ID") == [rid]
        else:
            assert response.status == 400 and body["error"] == "INVALID_ID"
            assert "X-Request-ID" not in response.headers and body["id"] is None
    finally:
        c.close()


def test_startup_and_route(server):
    assert verify_startup(server)["instance"] == server.instance
    status, h = call(server, method="HEAD")
    assert (
        status == 200
        and h["X-ERS-Instance"] == server.instance
        and "POST" in h["Allow"]
    )
    assert call(server, path="/api/audio", method="HEAD")[0] == 404
    assert call(server, method="HEAD", Origin="http://other.invalid")[0] == 403
    assert call(server, path="/api/health", method="GET", **{"X-ERS": ""})[0] == 403


def test_duplicate_and_startup_error(server):
    for port, message in [(server.server_port, "Cannot bind"), (65536, "Port must")]:
        p = subprocess.run(
            [sys.executable, "-m", "preview", "--port", str(port)],
            capture_output=True,
            text=True,
            timeout=18,
        )
        assert p.returncode != 0 and message in p.stderr
    assert verify_startup(server)["instance"] == server.instance


@pytest.mark.parametrize(
    "body,status",
    [
        (b"", 422),
        (b"RIFF" + b"!" * 24, 422),
        (b"not media", 415),
        (b"fLaCinvalid", 422),
        (b"OggS" + b"0" * 80, 415),
    ],
)
def test_invalid_audio(server, body, status):
    actual, d = call(server, body)
    assert actual == status and d["status"] == d["error"] == "INVALID_AUDIO"
    assert "estimate" not in d


def test_size_and_type(server):
    assert call(server, b"x", **{"Content-Length": str(MAX_BYTES + 1)})[0] == 413
    assert call(server, b"x", **{"Content-Type": "text/plain"})[0] == 400


def test_flac_stereo_missing_model(server):
    buf = io.BytesIO()
    sf.write(buf, np.zeros((44100, 2)), 44100, format="FLAC")
    status, d = call(server, buf.getvalue())
    assert status == 200 and d["estimate"]["status"] == "MODEL_UNAVAILABLE"
    info = d["media"]["audio"]
    assert (
        info["original_media"]["channels"] == 2
        and info["processed_media"]["channels"] == 1
    )
    assert (
        info["processed_media"]["sample_rate"] == 16000
        and info["quality_metrics"]["silence_ratio"] == 1
    )
    assert d["timing"]["audio"]["model_inference_ms"] is None


def test_backend_error_sanitized(server):
    # Induce a real incompatible server state without returning an artificial API response.
    engine = server.engine
    try:
        server.engine = None
        status, d = call(server, method="GET", path="/api/health")
        assert status == 500 and d == dict(
            error="INTERNAL", status="PROCESSING_ERROR", id=None
        )
    finally:
        server.engine = engine
    assert verify_startup(server)["instance"] == server.instance


def test_live_model_output_contract():
    e = Engine(models_dir="build/ers-models")
    try:
        d = e.run("audio-check", {"audio": Path("build/ers-speech.wav").read_bytes()})
        validate_measurements(d)
        a = d["estimate"]["modalities"]["audio"]["evidence"][0]
        assert a["prediction"] and a["model_inference_ms"] > 0
        a["raw_logits"][a["prediction"]["label_id"]] = float("nan")
        with pytest.raises(RuntimeError):
            validate_measurements(d)
    finally:
        e.close()

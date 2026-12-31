"""Local synthetic integration checks using pinned networks and the HTTP server."""

import json
from http.client import HTTPConnection
from threading import Thread
from time import sleep

import pytest

from preview.engine import Engine, Problem
from preview.server import Server
from tests.media.fixtures import movie, picture, waveform


@pytest.fixture(scope="module")
def engine():
    runtime = Engine("tests/models/registry", test_fixtures=True)
    yield runtime
    runtime.close()


def test_registry_absent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runtime = Engine("registry", test_fixtures=True)
    try:
        assert runtime.health()["state"] == "MODEL_UNAVAILABLE"
        with pytest.raises(Problem, match="ERS_005"):
            runtime.run("a", {"vision": picture()})
        assert runtime.health()["last_success"] is None
    finally:
        runtime.close()


def test_budget_and_cancellation(engine):
    ctx = engine.begin("a", {"video": b""})
    engine.control("a", "pause")
    assert engine.health("a")["progress"]["paused"]
    assert engine.health("b")["progress"] is None
    with pytest.raises(Problem, match="BUSY"):
        engine.begin("b", {})
    with pytest.raises(Problem, match="NO_JOB"):
        engine.control("b", "cancel")
    engine.control("a", "resume")
    engine.control("a", "cancel")
    with pytest.raises(Problem, match="CANCELLED"):
        engine.run("a", {"video": movie()}, ctx=ctx)
    assert engine.health()["active"] == 0


def test_deadline():
    runtime = Engine(timeout=10, test_fixtures=True)
    try:
        ctx = runtime.begin("t", {"vision": b""})
        sleep(0.02)
        with pytest.raises(Problem, match="TIMEOUT"):
            runtime.run("t", {"vision": picture()}, ctx=ctx)
    finally:
        runtime.close()


@pytest.mark.parametrize("k", ["vision", "audio", "video"])
def test_invalid(engine, k):
    with pytest.raises(Problem) as err:
        engine.run("a", {k: b"private-test"})
    assert err.value.status == 422 and "private" not in str(err.value)


def test_independent(engine):
    d = engine.run("a", dict(vision=picture(), audio=b"invalid"), 123)
    assert d["errors"]["audio"]
    assert d["estimate"]["modalities"]["vision"]["evidence"][0]["timestamp_us"] == 123
    assert d["estimate"]["estimated_signals"]["category"] == "INSUFFICIENT_EVIDENCE"


@pytest.fixture(scope="module")
def http(engine):
    with Server(0, engine) as srv:
        t = Thread(target=srv.serve_forever)
        t.start()

        def call(path="/api/infer", body=b"x", **headers):
            h = {
                "Origin": "http://" + srv.host,
                "X-ERS": "preview-v1",
                "X-Request-ID": "a" * 32,
                "Content-Type": "application/octet-stream",
                "X-Parts": '{"vision":1}',
                **headers,
            }
            c = HTTPConnection(srv.host, timeout=5)
            c.request("POST" if body is not None else "GET", path, body, h)
            res = c.getresponse()
            data = json.loads(res.read())
            if res.status == 200 and path == "/api/infer":
                durations = [
                    float(entry.split("=")[1])
                    for entry in res.headers["Server-Timing"].split(",")
                ]
                assert all(t > 0 for t in durations)
                assert durations[1] >= data["backend_ms"]
                assert all(v > 0 for v in data["transport"].values())
            assert res.headers["Cache-Control"] == "no-store"
            c.close()
            return res.status, data

        yield call
        srv.shutdown()
        t.join()


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Origin": "https://example.invalid"}, 403),
        ({"Host": "other.invalid"}, 403),
        ({"X-ERS": ""}, 403),
        ({"Content-Length": "16777217"}, 413),
        ({"X-Parts": '{"vision":1,"vision":1}'}, 400),
        ({"X-Parts": '{"audio":2}'}, 400),
        ({"X-Request-ID": "bad"}, 400),
        ({"X-Time-Us": "-1"}, 400),
        ({"X-Parts": '{"path":1}'}, 400),
    ],
)
def test_http_validation(http, headers, status):
    assert http(**headers)[0] == status


def test_http_multimodal(http):
    assert http("/api/health", None)[1]["state"] == "READY"
    inputs = {"vision": picture(), "audio": waveform(), "video": movie()}
    status, d = http(
        body=b"".join(inputs.values()),
        **{"X-Parts": json.dumps({k: len(v) for k, v in inputs.items()})},
    )
    assert status == 200
    assert d["media"]["video"]["decoded"] == 4
    assert d["estimate"]["fusion"]["strategy"] == "full"
    assert all(d["estimate"]["modalities"][k]["evidence"] for k in inputs)
    assert d["backend_ms"] > 0

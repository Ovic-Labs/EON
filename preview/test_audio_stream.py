"""Engineering checks on real audio processing, pinned CPU model and loopback transport."""

from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from threading import Thread
from time import perf_counter
from uuid import uuid4

import numpy as np
import pytest
import soundfile as sf
from eon_ers.cues import score_decision
from eon_ers.errors import InvalidInputError
from eon_ers.media import Context, audio
from eon_ers.signals import inspect_audio

from preview.engine import Engine
from preview.install_models import verified_source
from preview.server import Server


def test_model_download_restricts_redirects():
    from eon_ers.cues import SPECS, url

    for k in SPECS:
        assert verified_source(url(k)) == url(k)
    for path in (
        "file:///model",
        "http://huggingface.co/test",
        "https://huggingface.co.invalid/",
        "https://user@huggingface.co/",
        "https://huggingface.co:8080/",
    ):
        with pytest.raises(ValueError):
            verified_source(path)


def encode(samples, rate=48000, kind="WAV", subtype="PCM_16"):
    buf = BytesIO()
    sf.write(buf, samples, rate, format=kind, subtype=subtype)
    return buf.getvalue()


@pytest.mark.parametrize(
    "kind,fmt",
    [
        ("WAV", "PCM_U8"),
        ("WAV", "PCM_16"),
        ("WAV", "PCM_24"),
        ("WAV", "PCM_32"),
        ("WAV", "FLOAT"),
        ("FLAC", "PCM_24"),
    ],
)
def test_true_downsample_and_antialias(kind, fmt):
    t = np.arange(48000) / 48000
    wanted = np.sin(2 * np.pi * 750 * t)
    image = np.sin(2 * np.pi * 12000 * t)
    raw = encode(
        np.column_stack((0.6 * wanted + 0.2 * image, 0.2 * wanted + 0.2 * image)),
        kind=kind,
        subtype=fmt,
    )
    sound = audio.process(raw, target_rate=16000, mono=True)
    assert sound.samples.dtype == np.float32 and sound.samples.shape == (16000, 1)
    assert (
        sound.report["duration_us"]
        == sound.report["original"]["duration_us"]
        == 1000000
    )
    assert np.max(np.abs(sound.samples[50:-50, 0] - 0.4 * wanted[::3][50:-50])) < 0.012
    spec = np.abs(np.fft.rfft(sound.samples[:, 0]))
    assert spec.argmax() == 750 and spec[4000] < 0.005 * spec[750]


def test_decision_boundaries():
    x = score_decision(dict(neu=0.2878, hap=0.2366, ang=0.4382, sad=0.0373), 0.5, 0.1)
    assert x["leader"] == "ang" and x["reason"] == "LOW_SCORE"
    assert x["gap"] == pytest.approx(0.1504) and x["calibrated_probability"] is None
    assert score_decision(dict(a=0.54, b=0.46), 0.5, 0.1)["reason"] == "AMBIGUOUS"
    assert score_decision(dict(a=0.7, b=0.3), 0.5, 0.1)["reason"] is None
    assert score_decision(dict(a=0.5, b=0.5), 0.5, 0)["reason"] == "AMBIGUOUS"


def test_reject_truncated_chunks_and_invalid_samples():
    raw = bytearray(encode(np.ones(8000) * 0.1, 16000))
    raw[40:44] = (32000).to_bytes(4, "little")
    for body in [
        bytes(raw),
        encode([np.nan], subtype="FLOAT"),
        encode(np.zeros(48000 * 5)),
        b"",
        b"fLaC",
    ]:
        with pytest.raises(InvalidInputError):
            inspect_audio(body, Context())


@pytest.fixture(scope="module")
def srv():
    e = Engine(models_dir="build/ers-models")
    with Server(0, e) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
    e.close()


@pytest.mark.parametrize(
    "reason",
    ["SILENCE", "LOW_ENERGY", "SHORT_AUDIO", "CLIPPING", "NOISE", "PHASE_CANCELLED"],
)
def test_voice_filters(srv, reason):
    x = np.random.default_rng(1).normal(0, 0.15, 16000)
    samples = dict(
        SILENCE=np.zeros(16000),
        LOW_ENERGY=x * 0.01,
        SHORT_AUDIO=x[:1500],
        CLIPPING=np.sign(x),
        NOISE=x,
        PHASE_CANCELLED=np.column_stack([x, -x]),
    )[reason]
    data = srv.engine.run(uuid4().hex, {"audio": encode(samples, 16000)})
    row = data["estimate"]["modalities"]["audio"]["evidence"][0]
    if reason in ("NOISE", "PHASE_CANCELLED"):
        assert row["reason"] in (
            "SILENCE",
            "INSUFFICIENT_VOICE_ACTIVITY",
            "LOW_LEVEL_CONTRAST",
            "BROADBAND_NOISE",
        )
    else:
        assert row["reason"] == reason
    assert (
        row["status"] == "INSUFFICIENT_EVIDENCE" and row["model_inference_ms"] is None
    )
    assert row["scores"] == {} and not row["prediction"]


def post(s, route, blob=b"", token=None, stamp=0, **override):
    import json

    h = {
        "Origin": "http://" + s.host,
        "X-ERS": "preview-v1",
        "X-Request-ID": uuid4().hex,
        "Content-Type": "application/octet-stream",
        "X-Parts": json.dumps({"audio": len(blob)}),
        "X-Time-Us": str(stamp),
    }
    if token is not None:
        h["X-ERS-Stream"] = token
    c = HTTPConnection(s.host, timeout=20)
    try:
        c.request("POST", "/api/" + route, blob, {**h, **override})
        response = c.getresponse()
        return response.status, json.loads(response.read())
    finally:
        c.close()


def test_early_rejection_delivers_error_for_large_audio(srv):
    # Exercise the Windows close path with more than one socket buffer.
    body = Path("build/ers-speech.wav").read_bytes() * 8
    for _ in range(5):
        status, error = post(srv, "stream/infer", body)
        assert status == 403 and error["error"] == "STREAM_EXPIRED"


def test_stream_session_and_inference(srv):
    blob = Path("build/ers-speech.wav").read_bytes()
    one, two = [post(srv, "stream/start")[1]["stream"] for _ in range(2)]
    assert one != two
    assert post(srv, "stream/infer", blob)[0] == 403
    assert post(srv, "stream/infer", blob, "invalid")[0] == 403
    assert post(srv, "stream/start", Origin="http://other.invalid")[0] == 403
    assert (
        post(srv, "stream/infer", blob, one, **{"Content-Encoding": "gzip"})[0] == 400
    )
    assert (
        post(srv, "stream/infer", blob, one, **{"X-Parts": '{"../audio":1}'})[0] == 400
    )
    status, d = post(srv, "stream/infer", blob, one, 2000000)
    assert status == 200
    obs = d["estimate"]["modalities"]["audio"]["evidence"][0]
    assert obs["timestamp_us"] == 2000000 and obs["end_us"] > 2000000
    assert obs["model_inference_ms"] > 0 and list(obs["scores"]) == [
        "neu",
        "hap",
        "ang",
        "sad",
    ]
    dec = d["media"]["audio"]["decision"]
    assert dec["leader"] == obs["prediction"]["label_id"]
    assert one not in str(d) and one not in str(srv.engine.health())
    assert post(srv, "stream/infer", blob, one, 2000000)[0] == 409
    assert post(srv, "stream/infer", blob, one, 1000000)[0] == 409
    assert post(srv, "stream/stop", token=one)[0] == 200
    assert post(srv, "stream/infer", blob, one, 3000000)[0] == 403
    assert post(srv, "stream/infer", blob, two, 2000000)[0] == 200
    with srv.rate_lock:
        srv.streams.sessions[two] = (perf_counter() - 1, 2000000)
    assert post(srv, "stream/stop", token=two)[0] == 403


def test_rate_and_owner(srv):
    token = post(srv, "stream/start")[1]["stream"]
    with srv.rate_lock:
        srv.streams.owner = token
        srv.receiving = uuid4().hex
        rid = srv.receiving
    try:
        assert post(srv, "cancel", **{"X-Request-ID": rid})[0] == 403
        assert srv.receiving == rid
        assert post(srv, "stream/stop", token=token)[0] == 200
        assert srv.receiving is None
    finally:
        with srv.rate_lock:
            srv.receiving = None
            srv.streams.release()
    opened = [post(srv, "stream/start")[1]["stream"] for _ in range(12)]
    assert post(srv, "stream/start")[0] == 429
    for t in opened:
        assert post(srv, "stream/stop", token=t)[0] == 200


def test_interruption_stops_overlap(srv):
    x, hz = sf.read("build/ers-speech.wav")
    token = post(srv, "stream/start")[1]["stream"]
    try:
        status, d = post(
            srv, "stream/infer", encode(np.r_[x[:hz], np.zeros(hz)], hz), token
        )
        assert status == 200
        row = d["estimate"]["modalities"]["audio"]["evidence"][0]
        assert row["reason"] == "SPEECH_INTERRUPTED"
        assert not row["prediction"] and row["model_inference_ms"] is None
    finally:
        post(srv, "stream/stop", token=token)


def test_inference_failure_is_an_http_error(srv):
    net = srv.engine.cues.nets.pop("audio")
    try:
        status, d = post(srv, "infer", Path("build/ers-speech.wav").read_bytes())
        assert (
            status == 500 and d["error"] == "INFERENCE_FAILED" and "estimate" not in d
        )
    finally:
        srv.engine.cues.nets["audio"] = net


def test_recorded_and_overlapping_windows_share_model(srv):
    """Generated engineering speech. Compare the two entry points without assuming a label."""
    from scipy.signal import resample_poly

    data, hz = sf.read("build/ers-speech.wav")
    data = resample_poly(data, 48000, hz)
    # Separate admission counters keep this comparison independent of rate-limit tests.
    with Server(0, srv.engine) as endpoint:
        worker = Thread(target=endpoint.serve_forever, args=(0.02,))
        worker.start()
        try:
            token = post(endpoint, "stream/start")[1]["stream"]
            for i in range(2):
                body = encode(data[48000 * i : 48000 * (i + 2)])
                stamp = i * 1000000
                status, window = post(endpoint, "stream/infer", body, token, stamp)
                assert status == 200
                evidence = window["estimate"]["modalities"]["audio"]["evidence"][0]
                assert (
                    evidence["model_inference_ms"] > 0
                    and evidence["timestamp_us"] == stamp
                )
                status, clip = post(endpoint, "infer", body)
                assert status == 200
                recorded = clip["estimate"]["modalities"]["audio"]["evidence"][0]
                assert recorded["scores"] == pytest.approx(evidence["scores"], abs=1e-6)
                assert recorded["prediction"] == evidence["prediction"]
                assert (
                    clip["media"]["audio"]["processed_sha256"]
                    == window["media"]["audio"]["processed_sha256"]
                )
            assert post(endpoint, "stream/stop", token=token)[0] == 200
        finally:
            endpoint.shutdown()
            worker.join()


@pytest.mark.parametrize("offset,value", [(28, 16000), (32, 1), (34, 8)])
def test_reject_inconsistent_pcm_layout(offset, value):
    body = bytearray(encode(np.zeros(16000), 16000))
    body[offset : offset + 2] = value.to_bytes(2, "little")
    with pytest.raises(InvalidInputError):
        inspect_audio(bytes(body), Context())

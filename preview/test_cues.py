"""Local integration tests. See THIRD_PARTY_NOTICES.md for the pinned prerequisites."""

import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from eon_ers.cues import SPECS, CueRuntime, align, spectral_gate
from eon_ers.errors import InvalidInputError

from preview.engine import Engine, Problem

root = Path("build")
models = root / "ers-models"


@pytest.fixture(scope="module")
def engine():
    e = Engine(models_dir=models)
    try:
        for key, model in e.models.items():
            assert (
                model["loaded"] and model["model_artifact_sha256"] == SPECS[key]["pin"]
            )
        yield e
    finally:
        e.close()


def test_untrusted(tmp_path):
    (tmp_path / SPECS["vision"]["file"]).write_bytes(b"broken")
    r = CueRuntime(tmp_path)
    assert r.models["vision"]["stage"] == "REJECTED"
    assert r.detect(None)["status"] == "DETECTOR_UNAVAILABLE"
    assert r.predict("vision", None, {})["status"] == "MODEL_UNAVAILABLE"
    assert not r.nets


@pytest.mark.parametrize(
    "kw", [dict(threshold=0), dict(nms=1), dict(margin=-1), dict(threads=0)]
)
def test_reject_config(tmp_path, kw):
    with pytest.raises(InvalidInputError):
        CueRuntime(tmp_path, **kw)


def test_alignment(engine):
    x = np.zeros((100, 90, 3), np.uint8)
    with pytest.raises(InvalidInputError):
        align(x, np.zeros((5, 2)))
    assert engine.cues.detect(x[:, :, 0])["status"] == "DETECTOR_ERROR"


@pytest.mark.parametrize(
    "file,count,status",
    [
        ("portrait.jpg", 1, "SUCCESS"),
        ("small.png", 1, "FACE_TOO_SMALL"),
        ("empty.png", 0, "NO_FACE_DETECTED"),
        ("pair.png", 2, "MULTIPLE_FACES_DETECTED"),
    ],
)
def test_images(engine, file, count, status):
    d = engine.run("photo", dict(vision=(root / ("case-" + file)).read_bytes()))
    det = d["media"]["vision"]["face_detection"]
    assert det["status"] == status and len(det["boxes"]) == count
    v = d["estimate"]["modalities"]["vision"]["evidence"][0]
    if status == "SUCCESS":
        assert v["prediction"]["label_id"] == max(v["scores"], key=v["scores"].get)
        assert len(v["raw_logits"]) == 7 and sum(v["scores"].values()) == pytest.approx(
            1
        )
        assert len(det["boxes"][0]["landmarks"]) == 5 and len(v["crop_sha256"]) == 64
        assert not d["estimate"]["estimated_signals"]["probabilities_validated"]
    else:
        assert not v["prediction"] and v["model_inference_ms"] is None


def test_noise():
    assert (
        spectral_gate(np.random.default_rng(4).normal(0, 0.1, 16000))["reason"]
        == "BROADBAND_NOISE"
    )


@pytest.mark.parametrize("kind", ["short", "quiet", "tone", "clipped"])
def test_reject_non_speech(engine, kind):
    t = np.arange(16000) / 16000
    y = np.sin(2 * np.pi * (350 * t + 400 * t * t))
    buf = io.BytesIO()
    sf.write(
        buf,
        dict(short=y[:3200], quiet=y * 0, tone=y * 0.4, clipped=y * 10)[kind],
        16000,
        format="WAV",
    )
    d = engine.run("noise", dict(audio=buf.getvalue()))
    row = d["estimate"]["modalities"]["audio"]["evidence"][0]
    assert row["prediction"] is None and row["model_inference_ms"] is None


def test_combination(engine):
    parts = dict(
        vision=(root / "case-portrait.jpg").read_bytes(),
        video=(root / "case-frames.webm").read_bytes(),
    )
    d = engine.run("agree", parts)
    assert set(d["estimate"]["fusion"]["used"]) == {"vision", "video"}
    m = d["media"]["video"]
    assert (
        len(d["estimate"]["modalities"]["video"]["evidence"])
        == m["selected"]
        <= m["decoded"]
    )
    parts["audio"] = (root / "ers-speech.wav").read_bytes()
    est = engine.run("conflict", parts)["estimate"]
    assert all(m["status"] == "SUCCESS" for m in est["modalities"].values())
    assert est["conflict"]["status"] == "SIGNIFICANT_DISAGREEMENT"
    assert not est["fusion"]["used"] and not est["estimated_signals"]["category"]


def test_busy_cancel(engine):
    parts = dict(vision=(root / "case-portrait.jpg").read_bytes())
    ctx = engine.begin("pending", parts)
    with pytest.raises(Problem) as err:
        engine.run("busy", parts)
    assert err.value.status == 429
    engine.control("pending", "cancel")
    with pytest.raises(Problem):
        engine.run("pending", parts, ctx=ctx)
    assert engine.job is None


def test_calibration_plumbing(engine):
    from preview.evaluate_holdout import evaluate

    d = engine.run("eval", dict(vision=(root / "case-portrait.jpg").read_bytes()))
    # Sentinel reference exercises metrics arithmetic only. Never report this as truth.
    row = dict(group_hash="b" * 64, response=d, reference="neutral")
    manifest = dict(
        rights_reviewed=True,
        approval_reference="unit-test-only",
        development_groups=["a" * 64],
        holdout=[row],
    )
    report = evaluate(manifest, "vision")
    assert report["scored"] == 1 and report["calibration"] == "UNVALIDATED"
    row["group_hash"] = "a" * 64
    with pytest.raises(InvalidInputError):
        evaluate(manifest, "vision")


def test_missing_audio_video_models(tmp_path):
    e = Engine(models_dir=tmp_path)
    try:
        d = e.run(
            "missing",
            dict(
                audio=(root / "ers-speech.wav").read_bytes(),
                video=(root / "case-frames.webm").read_bytes(),
            ),
        )
        assert d["estimate"]["status"] == "MODEL_UNAVAILABLE"
        assert not d["estimate"]["fusion"]["used"]
        assert all(t["model_inference_ms"] is None for t in d["timing"].values())
    finally:
        e.close()


def test_multiple_faces_video(engine):
    import av
    import cv2

    pixels = cv2.imread(str(root / "case-pair.png"))
    buf = io.BytesIO()
    with av.open(buf, mode="w", format="webm") as mux:
        track = mux.add_stream("libvpx", rate=4)
        track.codec_context.width, track.codec_context.height = (
            pixels.shape[1],
            pixels.shape[0],
        )
        track.codec_context.pix_fmt = "yuv420p"
        for idx in range(3):
            f = av.VideoFrame.from_ndarray(pixels, format="bgr24")
            f.pts = idx
            mux.mux(track.encode(f))
        mux.mux(track.encode())
    d = engine.run("pair", dict(video=buf.getvalue()))
    assert not d["estimate"]["fusion"]["used"]
    assert all(
        f["face_detection"]["status"] == "MULTIPLE_FACES_DETECTED"
        for f in d["media"]["video"]["frames"]
    )


def test_threshold_and_timestamp(engine):
    img = (root / "case-portrait.jpg").read_bytes()
    clip = (root / "case-frames.webm").read_bytes()
    d = engine.run("offset", dict(vision=img, video=clip), stamp=5000000)
    assert not d["estimate"]["fusion"]["used"]
    assert "TIMESTAMP_MISMATCH" in d["estimate"]["uncertainty"]["sources"]
    old = engine.cues.minimum
    try:
        engine.cues.minimum = 1
        d = engine.run("strict", dict(vision=img))
        v = d["estimate"]["modalities"]["vision"]["evidence"][0]
        assert v["reason"] == "LOW_SCORE" and not v["prediction"] and v["scores"]
    finally:
        engine.cues.minimum = old

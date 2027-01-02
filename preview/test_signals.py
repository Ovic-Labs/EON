"""Extra tests for the preview dependencies. Generated media only."""

from hashlib import sha256
from io import BytesIO
from itertools import combinations
from pathlib import Path
from struct import pack

import cv2
import numpy as np
import pytest
import soundfile as sf
from eon_ers.config import ERSConfig
from eon_ers.media import Context
from eon_ers.signals import read_image

from preview.engine import Engine, Problem
from tests.media.fixtures import movie, picture, waveform


@pytest.fixture(scope="module")
def engine():
    service = Engine("tests/models/registry")
    yield service
    service.close()


def png(x):
    ok, data = cv2.imencode(".png", x)
    assert ok
    return data.tobytes()


@pytest.mark.parametrize("size", [2048, 2500])
def test_original_rgba(size):
    x = np.zeros((size, size, 4), np.uint8)
    x[0, 0] = [0, 0, 255, 128]
    image, meta, _ = read_image(png(x), Context(ERSConfig(memory_limit_mb=512)))
    assert meta["original_media"]["has_alpha"]
    assert meta["original_media"]["width"] == meta["processed_media"]["height"] == size
    assert image.pixels[0, 0].tolist() == [255, 127, 127]
    assert image.pixels[-1, -1].tolist() == [255, 255, 255]


def test_background_and_gray():
    x = png(np.zeros((45, 35, 4), np.uint8))
    a, m, _ = read_image(x, Context(), (1, 2, 3))
    assert a.pixels[0, 0].tolist() == [1, 2, 3]
    assert m["processed_sha256"] != read_image(x, Context())[1]["processed_sha256"]
    assert read_image(png(np.zeros((80, 30), np.uint8)), Context())[0].pixels.shape == (
        80,
        30,
        3,
    )


def test_jpeg_orientation():
    data = picture("JPEG", size=(40, 60))
    exif = b"Exif\0\0II*\0" + pack("<IHHHIH", 8, 1, 274, 3, 1, 6) + bytes(6)
    result, info, _ = read_image(
        data[:2] + b"\xff\xe1" + pack(">H", len(exif) + 2) + exif + data[2:], Context()
    )
    assert info["original_media"]["width"] == 40
    assert result.pixels.shape == (40, 60, 3)
    assert "orientation:6" in info["preprocessing_operations"]


def test_watermark_blur_and_no_face(engine):
    x = np.full((160, 320, 3), 128, np.uint8)
    cv2.putText(x, "TEST", (25, 98), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
    a, b = [
        engine.run("k", dict(vision=png(frame)))["media"]["vision"]
        for frame in (x, cv2.GaussianBlur(x, (13, 13), 4))
    ]
    assert a["quality_metrics"]["blur_score"] > b["quality_metrics"]["blur_score"]
    assert a["face_detection"]["status"] == "NO_FACE_DETECTED"
    assert a["face_detection"]["boxes"] == []


def test_hashes(engine):
    x, y = picture(), picture(color="blue")
    a, b, c = [engine.run("k", dict(vision=data)) for data in (x, y, x)]
    assert a["input_sha256"] == c["input_sha256"] == {"vision": sha256(x).hexdigest()}
    assert a["input_sha256"] != b["input_sha256"]
    assert a["config_sha256"] == b["config_sha256"]
    assert (
        a["media"]["vision"]["processed_sha256"]
        != b["media"]["vision"]["processed_sha256"]
    )
    assert a["model_artifact_sha256"] == {}
    assert engine.health()["last_success"] is None


@pytest.mark.parametrize(
    "keys",
    [s for n in range(1, 4) for s in combinations(("vision", "audio", "video"), n)],
)
def test_no_production_fixture(engine, keys):
    inputs = {"vision": picture(), "audio": waveform(), "video": movie()}
    out = engine.run("k", {k: inputs[k] for k in keys})
    assert out["execution"] == "NO_FUSION" and out["mode"] == "SIGNAL_ANALYSIS"
    e = out["estimate"]
    assert e["status"] == "MODEL_UNAVAILABLE" and not e["fusion"]["used"]
    assert e["estimated_signals"]["category"] is None
    for k, m in e["modalities"].items():
        assert m["status"] == ("MODEL_UNAVAILABLE" if k in keys else "DISABLED")
    assert (
        sum(t["total_ms"] for t in out["timing"].values()) <= out["backend_ms"] + 0.005
    )
    for t in out["timing"].values():
        assert t["model_inference_ms"] is None
        assert (
            sum(v for k, v in t.items() if v is not None and k != "total_ms")
            <= t["total_ms"] + 0.005
        )


def test_silence(engine):
    buf = BytesIO()
    sf.write(buf, np.zeros((4800, 2)), 48000, format="WAV")
    info = engine.run("k", dict(audio=buf.getvalue()))["media"]["audio"]
    assert info["processed_media"]["sample_rate"] == 16000
    assert info["acoustics"]["speech_fraction"] == 0
    assert info["acoustics"]["median_periodicity_hz"] is None
    assert info["quality_metrics"]["silence_ratio"] == 1


def test_timestamps(engine):
    v = engine.run("k", dict(video=movie(stamps=(0, 40, 200, 400))))["media"]["video"]
    assert [f["timestamp_us"] for f in v["frames"]] == [0, 200000, 400000]
    assert v["skipped"] == 1
    assert (
        engine.run("k", dict(video=movie()))["media"]["video"]["status"]
        == "INSUFFICIENT_FRAMES"
    )


@pytest.mark.parametrize("key", ["vision", "video", "audio"])
def test_bad_input(engine, key):
    with pytest.raises(Problem):
        engine.run("k", {key: b"corrupt"})
    with pytest.raises(Problem):
        engine.run("k", {key: b""})


def test_partial(engine):
    d = engine.run("k", dict(audio=b"bad", vision=picture()))
    assert d["estimate"]["status"] == "PARTIALLY_COMPLETED"
    assert d["errors"]["audio"]
    assert d["media"]["vision"]["face_detection"]["status"] == "LOW_RESOLUTION"


def test_installed_cascade_integrity(tmp_path, monkeypatch):
    from eon_ers.signals import Detector

    name = "haarcascade_frontalface_default.xml"
    raw = (Path(cv2.data.haarcascades) / name).read_bytes()
    monkeypatch.setattr(cv2.data, "haarcascades", str(tmp_path))
    xml = tmp_path / name
    for newline in (b"\n", b"\r\n"):
        data = raw.replace(b"\r\n", b"\n").replace(b"\n", newline)
        xml.write_bytes(data)
        detector = Detector()
        assert detector.net is not None
        assert detector.digest == sha256(data).hexdigest()
    xml.write_bytes(raw + b" ")
    rejected = Detector()
    assert rejected.net is None and rejected.digest is None

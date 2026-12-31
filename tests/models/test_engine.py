import hashlib
import json
from pathlib import Path

import av
import numpy as np
import pytest
from eon_ers import ERS
from eon_ers.engine.data import materialize, taxonomy
from eon_ers.engine.decision import Policy, decide
from eon_ers.engine.features import acoustic
from eon_ers.engine.training import Config, fit, read
from eon_ers.errors import (
    ConfigurationError,
    InvalidInputError,
    ModelUnavailableError,
    ResourceError,
    RuntimeError,
)
from eon_ers.media import Context, audio, vision
from eon_ers.media.dataset import Registry, manifest, split
from jsonschema import validate
from media.fixtures import movie, waveform
from media.test_data import RECORD, make, note

from scripts.fixture_corpus import corpus, icon, tone


def model(kind):
    path = Path(
        "tests/models/registry", f"ers-{kind}-synthetic", "0.1.0", "weights.eon"
    )
    return path, json.loads(path.with_name("manifest.json").read_text())["sha256"]


def verify(result):
    validate(
        result.as_dict(),
        json.loads(
            (
                Path(__file__).resolve().parents[2]
                / "schemas/recognition/result.schema.json"
            ).read_text()
        ),
    )


def test_unavailable(tmp_path):
    sdk = ERS()
    with pytest.raises(ModelUnavailableError):
        sdk.analyze_image("missing.png")
    with pytest.raises(ModelUnavailableError):
        sdk.analyze_audio("missing.wav")
    path, pin = model("vision")
    with pytest.raises(ModelUnavailableError):
        sdk.load_model(path, pin)
    broken = tmp_path / "copy.eon"
    broken.write_bytes(path.read_bytes() + b" 1")
    for digest in (pin, hashlib.sha256(broken.read_bytes()).hexdigest()):
        with pytest.raises(ModelUnavailableError):
            sdk.load_model(broken, digest, experimental=True)
    sdk.close()
    with pytest.raises(RuntimeError):
        sdk.load_model(path, pin, experimental=True)


@pytest.mark.parametrize("kind", ["vision", "audio"])
def test_batches(kind):
    with ERS() as sdk:
        sdk.load_model(*model(kind), experimental=True)
        x, y = corpus(kind).partitions["test"]
        result = sdk.analyze_batch(kind, x, [1.0] * len(x), list(range(len(x))))
        assert len(result) == len(y) and result[0].timestamp_us == 0
        assert len({r.prediction["label_id"] for r in result if r.prediction}) == 3
        for r in result[:3]:
            verify(r)
        for invalid in [
            np.ones((2, 20)),
            np.full((1, 256), np.nan),
            np.full((1, 256), 2.0),
        ]:
            with pytest.raises(InvalidInputError):
                sdk.analyze_batch(kind, invalid, [1.0], [0])
        assert (
            sdk.analyze_batch(kind, np.zeros((1, 256)), [1.0], [0])[0].uncertainty[
                "status"
            ]
            == "unknown"
        )


def test_image(tmp_path, monkeypatch):
    rng = np.random.default_rng(123)
    pixels = icon(0, rng)
    rgb = np.repeat(pixels[:, :, None], 3, axis=2)
    frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
    codec = av.CodecContext.create("png", "w")
    codec.width = codec.height = 48
    codec.pix_fmt = "rgb24"
    from fractions import Fraction

    codec.time_base = Fraction(1, 1)
    raw = bytes(codec.encode(frame)[0])
    sdk = ERS()
    sdk.load_model(*model("vision"), experimental=True)
    monkeypatch.chdir(tmp_path)
    Path("fixture.png").write_bytes(raw)
    result = sdk.analyze_image("fixture.png", pre_cropped=True)
    verify(result)
    assert result.prediction == {"label_id": "icon_up"}
    assert sdk.analyze_image(raw).uncertainty["status"] == "insufficient_evidence"
    assert (
        sdk.analyze_image(vision.process(raw), box=(0, 0, 48, 48)).prediction
        == result.prediction
    )
    with pytest.raises(InvalidInputError):
        sdk.analyze_image(raw, box=(-1, 0, 48, 48))


def test_audio():
    with ERS() as sdk:
        sdk.load_model(*model("audio"), experimental=True)
        raw = tone(2, np.random.default_rng(126)).astype("<f4").tobytes()
        result = sdk.analyze_audio(raw, pcm=(16000, 1, "f32le"), timestamp_us=32)
        assert result.prediction == {"label_id": "tone_up"} and result.end_us == 1000032
        verify(result)
        assert (
            sdk.analyze_audio(audio.process(waveform(), mono=True)).confidence is None
        )
        assert sdk.analyze_audio(waveform()).status == "abstained"
        with pytest.raises(InvalidInputError):
            acoustic(np.array([np.nan]), 16)


def test_video():
    with ERS() as sdk:
        sdk.load_model(*model("vision"), experimental=True)
        clip = movie()
        frames = sdk.analyze_video(clip, 80, batch_size=2, pre_cropped=True)
        assert [(r.frame_index, r.timestamp_us) for r in frames["results"]] == [
            (0, 0),
            (2, 120000),
        ]
        verify(frames["results"][0])
        hits = []
        report = sdk.analyze_video(clip, 0, max_frames=2, sink=hits.append)
        assert (
            len(hits) == 2
            and not report["results"]
            and report["report"]["stream"]["status"] == "partial"
        )
        ctx = Context()
        ctx.cancel.set()
        with pytest.raises(ResourceError):
            sdk.analyze_video(clip, context=ctx)
        with pytest.raises(InvalidInputError):
            sdk.analyze_video(clip[:40])
        assert sdk.analyze_video(clip)["report"]["selected"] == 1


def test_resume(tmp_path):
    c = corpus("vision")
    cfg = Config(epochs=6, lr=0.008, augmentation=0.01)
    ref, meta = fit(c, cfg, tmp_path / "all", "full")
    fit(c, cfg, tmp_path / "half", "half", stop_after=3)
    path = tmp_path / "half/epoch-3.json"
    pin = json.loads(path.with_suffix(".json.pin").read_text())["sha256"]
    other, details = fit(c, cfg, tmp_path / "rest", "resume", resume=(path, pin))
    assert details["history"] == meta["history"]
    assert all(np.array_equal(a, b) for a, b in zip(ref, other, strict=True))
    with pytest.raises(InvalidInputError):
        read(path, "0" * 64)
    with pytest.raises(FileExistsError):
        fit(c, cfg, tmp_path / "all", "again")
    with pytest.raises(ConfigurationError):
        Config(optimizer="bad")
    assert len(taxonomy("vision")) == 7
    assert set(taxonomy("vision")).isdisjoint(taxonomy("audio"))


def test_ambiguous():
    result = decide(
        np.array([0.49, 0.51]),
        0.0,
        1.0,
        Policy(1, 0.7, 0.1, 0.5, 0.15),
        ("a", "b"),
        {},
        "vision",
        "d",
        "synthetic",
        0,
    )
    assert result.uncertainty["status"] == "ambiguous" and result.prediction is None


def test_registry_loader(tmp_path):
    rows = []
    notes = []
    sources = {}
    from media.fixtures import picture

    for i in range(50):
        raw = picture(color=(i, 30, 80))
        rows.append(make(i, f"g{i}", f"p{i}", refs=(f"a{i}",), data=raw))
        notes.append(
            note(
                f"a{i}",
                "generator",
                label=["icon_up", "icon_flat"][i % 2],
                method="machine",
                sample_id=f"s{i}",
            )
        )
        sources[f"r{i}"] = raw
    doc = manifest("d", "v1", rows)
    val = [r["group_id"] for r in rows if split(doc)[r["sample_id"]] == "validation"]
    with Registry(tmp_path / "reg.db") as registry:
        registry.register(RECORD)
        registry.publish(doc, sources, notes, annotation_version="a1", config={})

        def run():
            return materialize(
                registry,
                "d",
                "v1",
                sources,
                "vision",
                lambda raw: (
                    vision.process(raw, vision.Profile((16, 16), "GRAY"))
                    .pixels.flatten()
                    .astype(float)
                ),
                rights_review="fixture",
                labels=("icon_up", "icon_flat"),
                calibration_groups=frozenset(val[:1]),
            )

        assert set(run().partitions) == {"train", "validation", "calibration", "test"}
        sources["r0"] = b"bad"
        with pytest.raises(InvalidInputError):
            run()

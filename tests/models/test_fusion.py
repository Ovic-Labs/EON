from dataclasses import replace
from pathlib import Path

import pytest
from eon_ers import ERS, errors
from eon_ers.media import Context
from eon_ers.multimodal.fusion import combine, conflict, interpret, uncertainty
from eon_ers.multimodal.normalize import MAPPING, normalize
from eon_ers.multimodal.pipeline import analyze
from eon_ers.multimodal.reliability import assess
from eon_ers.multimodal.request import PATH, STRATEGIES, Options, Request, Sample


def test_request():
    r = Request(Context(), Options())
    r.collect(ERS(), {"audio": Sample(b"x"), "vision": Sample(b"")})
    assert r.history == list(PATH)
    assert r.errors == {"audio": "ERS_005", "vision": "ERS_001"}
    r.step("FAILED")
    with pytest.raises(errors.InvalidInputError):
        r.step("COMPLETED")


@pytest.mark.parametrize(
    "kw",
    [
        dict(enabled=()),
        dict(frames=True),
        dict(quality=float("nan")),
        dict(strategy="x"),
        dict(interval_ms=5000),
    ],
)
def test_config(kw):
    with pytest.raises(errors.ConfigurationError):
        Options(**kw)


def test_window():
    from types import SimpleNamespace

    from eon_ers.multimodal.temporal import smooth, window

    def run(*t):
        return window(
            [SimpleNamespace(timestamp_us=x, frame_index=None) for x in t], Options()
        )

    for t in [(0, 0), (1, 0), (-1,)]:
        with pytest.raises(errors.InvalidInputError):
            run(*t)
    rows, info = run(0, 3000000, 3100000, 3400000)
    assert len(rows) == 3 and info["missing"] == 2 and info["variable_rate"]
    assert smooth([[1.0, 0.0], [0.0, 1.0]], 0.5)["abrupt_changes"] == 1


@pytest.fixture(scope="module")
def sdk():
    with ERS() as e:
        for k, (pin, _, _) in MAPPING.items():
            e.load_model(
                Path("tests/models/registry") / f"ers-{k}-synthetic/0.1.0/weights.eon",
                pin,
                experimental=True,
            )
        yield e


def row(e, k="vision", i=0, t=0, q=1.0):
    n = e._network("vision" if k == "video" else k)
    return replace(n.predict(n.centers[i : i + 1], [q], [t])[0], modality=k)


def test_normalize(sdk):
    r = row(sdk, "audio", 2)
    assert normalize(r, "audio")[0] == r.confidence
    for patch in [
        dict(labels=["x"]),
        dict(sha256="0" * 64),
        dict(probabilities=[1.0, 1.0, 0.0]),
        dict(probabilities=[float("nan")] * 3),
        dict(scope="research"),
    ]:
        with pytest.raises(errors.InvalidInputError):
            normalize(replace(r, metadata={**r.metadata, **patch}), "audio")


def test_reliability(sdk):
    assert assess("audio", [row(sdk, "audio", q=0.0)], Options())["reliability"] is None
    a = assess("video", [row(sdk, "video"), row(sdk, "video", t=300000)], Options())
    assert a["status"] == "DEGRADED" and a["reliability"] == 0.5


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_conflict(sdk, strategy):
    o = Options(strategy=strategy)
    items = {k: assess(k, [row(sdk, k)], o) for k in ("vision", "audio")}
    f = combine(items, o)
    assert sum(x["weight"] for x in items.values()) == pytest.approx(1.0)
    c = conflict(items, f["used"], o.conflict)
    assert interpret(items, f, c, o)["category"] == "AMBIGUOUS_MULTIMODAL_EVIDENCE"
    assert uncertainty(items, c)["increased"]


def test_pipeline(sdk):
    r = analyze(sdk, dict(vision=Sample(row(sdk)), audio=Sample(b"broken")))
    assert r.status == "PARTIALLY_COMPLETED" and r.fusion["used"] == ["vision"]
    assert r.modalities["audio"]["status"] == "INVALID"
    ctx = Context()
    ctx.cancel.set()
    assert analyze(sdk, {}, context=ctx).status == "CANCELLED"
    assert analyze(sdk, {}).status == "FAILED"


def test_stream(sdk):
    import asyncio

    from eon_ers.multimodal.stream import Session

    async def run():
        s = Session(sdk, Options(capacity=1))
        await s.start()
        a = s.submit("audio", Sample(row(sdk, "audio")))
        with pytest.raises(errors.ResourceError):
            s.submit("video", Sample(row(sdk, "video")))
        await a
        for i in range(3):
            r = await s.submit_video(Sample(row(sdk, "video", 2, 100000 * i)))
            assert len(r.modalities["video"]["evidence"]) == i + 1
        assert await s.get_latest_result() is r
        await s.stop()
        assert not s.cache and not s.latest

    asyncio.run(run())


def test_raw_three(sdk):
    import numpy as np
    from eon_ers.media.vision import Picture, Raster

    from scripts.fixture_corpus import icon, tone

    rng = np.random.default_rng(407)
    rgb = np.repeat(icon(0, rng)[:, :, None], 3, axis=2)
    image = Picture(rgb, {"color_space": "RGB"})
    frames = ((t, Raster(rgb)) for t in [0, 40000, 110000, 200000, 310000])
    pcm = Sample(
        (tone(2, rng) * 32767).astype("<i2").tobytes(), pcm=(16000, 1, "s16le")
    )
    r = sdk.analyze_multimodal(
        image=Sample(image, pre_cropped=True),
        audio=pcm,
        video=Sample(frames, pre_cropped=True),
    )
    assert r.status == "COMPLETED", r.processing
    assert r.modalities["video"]["temporal"]["frames"] == 3
    assert r.estimated_signals["category"] == "fixture_up"
    assert sdk.analyze_multimodal(image=image).decision()["scores"] == []


@pytest.mark.parametrize("kind", ["image", "video", "audio"])
def test_corrupt(sdk, kind, capsys):
    r = sdk.analyze_multimodal(**{kind: Sample(b"private", source_id="secret")})
    assert r.status == "FAILED" and r.processing["errors"]
    assert all(
        x not in str(r.as_dict()) + capsys.readouterr().err
        for x in ("private", "secret")
    )


def test_abstention_and_redaction(sdk):
    v = Sample(row(sdk), source_id="sensitive")
    r = sdk.analyze_multimodal(image=v, audio=row(sdk, "audio", q=0, t=500000))
    assert not r.fusion["used"] and "sensitive" not in str(r)
    assert r.conflict["status"] == "UNASSESSABLE"
    assert (
        sdk.analyze_multimodal(image=v, options=Options(redact=False)).modalities[
            "vision"
        ]["source_id"]
        == "sensitive"
    )


def test_limits(sdk, monkeypatch):
    from eon_ers import ERSConfig
    from eon_ers.media import common

    ctx = Context(ERSConfig(timeout_ms=1))
    monkeypatch.setattr(common, "monotonic", lambda: ctx.start + 0.01)
    result = sdk.analyze_multimodal(image=row(sdk), context=ctx)
    assert result.status == "FAILED" and result.processing["error"] == "ERS_004"
    assert ERS(max_input_bytes=1).analyze_multimodal(audio=b"ab").processing[
        "errors"
    ] == {"audio": "ERS_004"}
    assert (
        ERS().analyze_multimodal(video=b"abc").modalities["video"]["reason"]
        == "MODEL_UNAVAILABLE"
    )


@pytest.mark.parametrize("n", [80, 16000])
def test_silent(sdk, n):
    r = sdk.analyze_multimodal(audio=Sample(bytes(n), pcm=(16000, 1, "s16le")))
    assert r.modalities["audio"]["status"] == "INSUFFICIENT_EVIDENCE"


def test_cancel_during(sdk, monkeypatch):
    ctx = Context()
    original = sdk.analyze_audio

    def cancel(*args, **kwargs):
        result = original(*args, **kwargs)
        ctx.cancel.set()
        return result

    monkeypatch.setattr(sdk, "analyze_audio", cancel)
    r = sdk.analyze_multimodal(
        audio=Sample(bytes(16000), pcm=(16000, 1, "s16le")), context=ctx
    )
    assert r.status == "CANCELLED" and not r.explanation["available"]


def test_stream_interruption(sdk):
    import asyncio

    async def run():
        s = sdk.create_stream_session()
        await s.start()
        job = s.submit("audio", Sample(row(sdk, "audio")))
        await s.stop(cancel=True)
        assert job.cancelled() and s.queue.empty()
        with pytest.raises(errors.RuntimeError):
            await s.start()

    asyncio.run(run())


@pytest.mark.parametrize("case", ["empty", "three", "invalid", "silent"])
def test_schema(sdk, case):
    import json

    from jsonschema import Draft202012Validator

    schema = Draft202012Validator(
        json.loads(Path("schemas/multimodal/estimate.schema.json").read_text())
    )
    inputs = (
        dict(image=row(sdk), audio=row(sdk, "audio", 2), video=[row(sdk, "video")])
        if case == "three"
        else {"audio": b"bad"}
        if case == "invalid"
        else {"audio": row(sdk, "audio", q=0)}
        if case == "silent"
        else {}
    )
    r = sdk.analyze_multimodal(**inputs).as_dict()
    schema.validate(r)
    r["estimated_signals"]["probabilities_validated"] = True
    assert not schema.is_valid(r)

import numpy as np
import pytest
from eon_ers.errors import InvalidInputError, RuntimeError, UnsupportedOperationError
from eon_ers.media import File, audio, vision
from eon_ers.media.multimodal import align
from eon_ers.media.validation import validate
from eon_ers.media.video import Stream

from .fixtures import movie, picture, waveform


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP", "BMP"])
def test_image(fmt, tmp_path):
    data = picture(fmt)
    path = tmp_path / "input.bin"
    path.write_bytes(data)
    img = vision.process(
        File(tmp_path, path.name), vision.Profile(size=(16, 16), color="BGR")
    )
    path.unlink()
    validate("image", img.report)
    assert img.report["source_format"] == fmt
    assert img.pixels.shape == (16, 16, 3) and img.pixels.dtype == np.float32
    assert img.pixels[8, 8, 2] > 0.95 and img.pixels[8, 8, 0] < 0.05
    assert not img.pixels[0].any()
    assert 0.25 < img.report["quality"]["brightness"] < 0.35
    gray = vision.process(data, vision.Profile((4, 5), "GRAY", "stretch", False))
    assert gray.pixels.shape == (5, 4, 1) and gray.pixels.dtype == np.uint8


def test_image_invalid():
    with pytest.raises(InvalidInputError):
        vision.process(picture()[:35])
    with pytest.raises(UnsupportedOperationError):
        vision.process(b"invalid")


def test_adapters():
    with pytest.raises(UnsupportedOperationError):
        vision.detect(vision.process(picture()))
    face = vision.Face("f", "review", 20, 20, (1, 1, 18, 18), 0.7)
    assert vision.Landmark(face, 0, 10, 12).normalized() == (0.5, 0.6)
    with pytest.raises(InvalidInputError):
        vision.Landmark(face, 0, -1, 12).normalized()
    with pytest.raises(UnsupportedOperationError):
        audio.activity(audio.process(waveform()))


@pytest.mark.parametrize("fmt", ["WAV", "FLAC"])
def test_audio(fmt, tmp_path):
    path = tmp_path / "track.dat"
    path.write_bytes(waveform(fmt))
    a = audio.process(
        File(tmp_path, path.name),
        target_rate=8000,
        mono=True,
        normalize=True,
        timestamp_us=10,
    )
    validate("audio", a.report)
    assert a.samples.shape == (800, 1) and np.max(abs(a.samples)) == 1
    assert a.report["original"]["channels"] == 2 and a.report["quality"]["peak"] == 0.5
    assert a.report["source_format"] == fmt
    windows = list(a.segments(30))
    assert len(windows) == 4 and windows[-1][1] == 100010 and len(windows[-1][2]) == 80


def test_pcm():
    a = audio.process(bytes(32), pcm=(8000, 1, "s16le"), normalize=True)
    assert a.report["quality"]["silence_ratio"] == 1
    assert a.report["quality"]["snr_db"] is None
    assert audio.measure_pcm(b"\xff\x7f", 8000, 1)["quality"]["clipping_ratio"] == 1
    with pytest.raises(InvalidInputError):
        audio.measure_pcm(bytes(2), 12, 1)
    with pytest.raises(InvalidInputError):
        audio.measure_pcm(bytes(3), 8000, 1)
    with pytest.raises(InvalidInputError):
        audio.process(np.array([np.nan], "<f4").tobytes(), pcm=(8000, 1, "f32le"))
    with pytest.raises(InvalidInputError):
        audio.process(waveform()[:-2])


def test_video(tmp_path):
    path = tmp_path / "clip.bin"
    path.write_bytes(movie())
    with Stream(File(tmp_path, path.name), stride=2) as stream:
        stream.pause()
        with pytest.raises(RuntimeError):
            next(stream)
        stream.resume()
        frames = list(stream)
    validate("video", stream.report)
    assert [f.index for f in frames] == [0, 2]
    assert [f.timestamp_us for f in frames] == [0, 120000]
    assert stream.report["quality"]["irregular"] and stream.report["decoded"] == 4
    assert stream.container is None and stream.state == "closed"
    path.unlink()


def test_video_limits():
    with Stream(movie(), max_frames=2) as stream:
        assert len(list(stream)) == 2
        assert stream.report["status"] == "partial"
    with Stream(movie()) as stream:
        stream.cancel()
        assert not list(stream)
    with pytest.raises(UnsupportedOperationError):
        Stream(b"bad")
    with pytest.raises(InvalidInputError):
        Stream(movie()[:40])
    with Stream(
        iter(
            [
                (5, vision.Raster(np.zeros((8, 8, 3), np.uint8))),
                (5, vision.Raster(np.zeros((8, 8, 3), np.uint8))),
            ]
        )
    ) as stream:
        with pytest.raises(InvalidInputError):
            list(stream)
        assert (
            stream.report["status"] == "failed"
            and not stream.report["quality"]["timestamps_valid"]
        )
    with Stream(iter([(2, None)])) as stream:
        with pytest.raises(InvalidInputError):
            next(stream)
        assert (
            stream.report["quality"]["decode_errors"] == 1 and stream.state == "closed"
        )


def test_sync():
    a = audio.process(waveform(), source_id="mic", timestamp_us=5000).report
    with Stream(movie()) as stream:
        times = [f.timestamp_us for f in stream]
    kwargs = dict(
        clock_id="capture",
        audio_clock="capture",
        video_clock="capture",
        audio_offset_us=-5000,
    )
    aligned = align("s", audio=a, video=stream.report, frame_times=times, **kwargs)
    validate("multimodal", aligned)
    assert aligned["sources"][0]["source_id"] == "mic"
    assert aligned["quality"]["coverage"] == 0.5
    assert [row["sample_index"] for row in aligned["associations"]] == [
        0,
        640,
        None,
        None,
    ]
    assert align("s", audio=a, **kwargs)["missing"] == ["video"]
    assert align("s", video=stream.report, frame_times=times, **kwargs)["missing"] == [
        "audio"
    ]
    assert (
        align("s", audio=a, video=stream.report, frame_times=[None], **kwargs)["status"]
        == "unsynchronized"
    )
    assert (
        align(
            "s",
            audio=a,
            video=stream.report,
            frame_times=times,
            tolerance_us=30000,
            **kwargs,
        )["quality"]["coverage"]
        == 0.75
    )
    with pytest.raises(InvalidInputError):
        align("s", clock_id="wall", audio=a, audio_clock="capture")
    with pytest.raises(InvalidInputError):
        align("s", video=stream.report, frame_times=[10, 9], **kwargs)

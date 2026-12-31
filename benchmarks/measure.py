"""CPU-only synthetic measurements, run from repository root after wheel install."""

import json
import platform
import statistics
import sys
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from threading import Event, Thread
from time import perf_counter

import av
import psutil
from eon_ers import ERSConfig
from eon_ers.media import Context, audio, vision
from eon_ers.media.multimodal import align
from eon_ers.media.video import Stream

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from media.fixtures import movie, picture, waveform  # noqa: E402

proc = psutil.Process()


def rss():
    return proc.memory_info().rss


def measure(fn, repeats=50):
    fn()
    stop = Event()
    samples = [rss()]

    def record():
        while not stop.wait(0.003):
            samples.append(rss())

    watcher = Thread(target=record)
    watcher.start()
    elapsed = []
    try:
        for _ in range(repeats):
            start = perf_counter()
            fn()
            elapsed.append(perf_counter() - start)
    finally:
        stop.set()
        watcher.join()
    samples.append(rss())
    return dict(
        iterations=repeats,
        median_ms=1000 * statistics.median(elapsed),
        per_second=repeats / sum(elapsed),
        initial_rss=samples[0],
        peak_sampled_rss=max(samples),
        final_rss=samples[-1],
    )


def main():
    png = picture(size=(640, 480))
    wav = waveform()
    image = vision.decode(png, Context())
    profile = vision.Profile((224, 224))
    sound = audio.process(wav)

    def picture_pipeline():
        vision.process(png, profile)

    results = dict(
        platform=platform.platform(),
        cpu=platform.processor(),
        logical_cores=psutil.cpu_count(),
        physical_memory=psutil.virtual_memory().total,
        python=platform.python_version(),
        versions={
            key: version(key) for key in ("av", "numpy", "scipy", "soundfile", "psutil")
        },
        device="cpu",
        config=dict(
            image="640x480 PNG to 224x224 normalized RGB",
            audio="100ms stereo s16 WAV 16k to 8k, 20ms segments",
            video="160x90 FFV1 Matroska 25fps 12000 frames",
            sync="100 timestamps at 1 ms spacing, 16 kHz, 20ms tolerance",
            workers=1,
        ),
    )
    results["image_decode"] = measure(lambda: vision.decode(png, Context()))
    results["preprocess"] = measure(
        lambda: vision.preprocess(image, profile, Context())
    )
    results["image_pipeline"] = measure(picture_pipeline)
    results["audio_decode"] = measure(lambda: audio.decode(wav, Context()))
    results["resample"] = measure(
        lambda: audio.resample(sound.samples, 16000, 8000, Context())
    )
    results["segment"] = measure(lambda: list(sound.segments()))
    clip = movie(range(0, 480000, 40), size=(160, 90))
    raw_ms = []
    with av.open(BytesIO(clip), format="matroska") as container:
        track = container.streams.video[0]
        track.codec_context.thread_count = 1
        decoder = container.decode(track)
        for _ in range(12000):
            before = perf_counter()
            next(decoder)
            raw_ms.append((perf_counter() - before) * 1000)
    readings = [rss()]
    latency = []
    start = perf_counter()
    with Stream(clip, context=Context(ERSConfig(timeout_ms=600000))) as stream:
        while True:
            before = perf_counter()
            try:
                frame = next(stream)
            except StopIteration:
                break
            latency.append((perf_counter() - before) * 1000)
            if frame.index % 100 == 0:
                readings.append(rss())
            if frame.timestamp_us != 40000 * frame.index:
                raise ValueError("timestamp mismatch")
        size = frame.picture.pixels.nbytes
    elapsed = perf_counter() - start
    if len(latency) != 12000 or stream.state != "closed":
        raise ValueError("incomplete decode")
    results["video"] = dict(
        frames=len(latency),
        seconds=elapsed,
        fps=len(latency) / elapsed,
        median_decode_ms=statistics.median(raw_ms),
        median_extract_ms=statistics.median(latency),
        encoded_bytes=len(clip),
        frame_bytes=size,
        initial_rss=readings[0],
        peak_sampled_rss=max(readings),
        final_rss=rss(),
        status=stream.report["status"],
    )
    with Stream(movie(range(0, 100, 1))) as sync_stream:
        stamps = [f.timestamp_us for f in sync_stream]

    def sync():
        return align(
            "bench",
            audio=sound.report,
            video=sync_stream.report,
            frame_times=stamps,
            clock_id="shared",
            audio_clock="shared",
            video_clock="shared",
        )

    results["sync"] = dict(**measure(sync), **sync()["quality"], rows=len(stamps))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

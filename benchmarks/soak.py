"""Repeated open, drain and close across a minimum of two minutes."""

import json
import sys
from pathlib import Path
from time import perf_counter

import psutil
from eon_ers.media.video import Stream

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from media.fixtures import movie  # noqa: E402


def main():
    data = movie(range(0, 40000, 40), size=(160, 90))
    proc = psutil.Process()
    initial = proc.memory_info().rss
    samples = []
    start = perf_counter()
    while perf_counter() - start < 120:
        with Stream(data) as stream:
            for index, frame in enumerate(stream):
                if frame.timestamp_us != index * 40000:
                    raise ValueError("timestamp mismatch")
        if (
            stream.report["decoded"] != 1000
            or stream.report["status"] != "processed"
            or stream.container is not None
        ):
            raise ValueError("incomplete stream")
        samples.append(proc.memory_info().rss)
    print(
        json.dumps(
            dict(
                seconds=perf_counter() - start,
                cycles=len(samples),
                frames=len(samples) * 1000,
                initial_rss=initial,
                peak_after_close=max(samples),
                final_rss=samples[-1],
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

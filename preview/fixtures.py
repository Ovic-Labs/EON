"""Generate tiny local engineering inputs for the browser checks."""

import sys
from pathlib import Path

import av

from tests.media.fixtures import picture, raster, waveform


def generate(folder):
    checker = tuple(
        tuple((40 + 180 * ((x // 4 + y // 4) % 2),) * 3 for x in range(48))
        for y in range(48)
    )
    (folder / "unknown.png").write_bytes(picture(size=(48, 48), color=checker))
    (folder / "frame.png").write_bytes(picture())
    (folder / "input.wav").write_bytes(waveform())
    with av.open(str(folder / "clip.webm"), "w") as container:
        track = container.add_stream("libvpx", rate=25)
        track.codec_context.width, track.codec_context.height = 320, 240
        track.codec_context.pix_fmt = "yuv420p"
        track.codec_context.options = {"deadline": "realtime"}
        for i in range(150):
            frame = raster((320, 240), (i, 70, 100))
            frame.pts = i
            container.mux(track.encode(frame))
        container.mux(track.encode())


if __name__ == "__main__":
    generate(Path(sys.argv[1]))

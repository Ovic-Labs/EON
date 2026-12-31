from fractions import Fraction
from io import BytesIO

import av
import numpy as np
import soundfile as sf


def raster(size, color):
    rgb = np.empty((size[1], size[0], 3), dtype=np.uint8)
    rgb[:] = dict(red=(255, 0, 0), blue=(0, 0, 255)).get(color, color)
    return av.VideoFrame.from_ndarray(rgb, format="rgb24")


def picture(fmt="PNG", color="red", size=(16, 12)):
    name, pixel = {
        "PNG": ("png", "rgb24"),
        "BMP": ("bmp", "bgr24"),
        "JPEG": ("mjpeg", "yuvj420p"),
        "WEBP": ("libwebp", "yuv420p"),
    }[fmt]
    codec = av.CodecContext.create(name, "w")
    codec.width, codec.height = size
    codec.pix_fmt = pixel
    codec.time_base = Fraction(1, 25)
    frame = raster(size, color).reformat(format=pixel)
    return b"".join(bytes(packet) for packet in codec.encode(frame) + codec.encode())


def waveform(fmt="WAV"):
    out = BytesIO()
    signal = np.sin(2 * np.pi * 440 * np.arange(1600) / 16000) * 0.5
    sf.write(
        out, np.stack([signal, signal], axis=1), 16000, format=fmt, subtype="PCM_16"
    )
    return out.getvalue()


def movie(stamps=(0, 40, 120, 160), size=(32, 24)):
    out = BytesIO()
    with av.open(out, "w", format="matroska") as container:
        track = container.add_stream("ffv1", rate=25)
        track.codec_context.width, track.codec_context.height = size
        track.codec_context.pix_fmt = "yuv420p"
        track.time_base = track.codec_context.time_base = Fraction(1, 1000)
        for t in stamps:
            frame = raster(size, (t % 256, 70, 100))
            frame.pts = t
            frame.time_base = Fraction(1, 1000)
            container.mux(track.encode(frame))
        container.mux(track.encode())
    return out.getvalue()

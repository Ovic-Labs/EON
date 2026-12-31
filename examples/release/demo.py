"""Offline synthetic smoke test. Supply the local registry as a relative path."""

import asyncio
import sys

import numpy as np
from eon_ers import ERS
from eon_ers.batch import Job
from eon_ers.errors import ERSError
from eon_ers.media.vision import Picture, Raster
from eon_ers.multimodal import Sample


async def main(root):
    with ERS(model_directory=root, thread_count=1, device="cpu") as sdk:
        for kind in ("vision", "audio"):
            sdk.activate("ers-" + kind + "-synthetic", experimental=True)
        # Generate test signals only. An abstention is a legitimate result.
        y, x = np.indices((48, 48))
        rgb = np.repeat((((x + y) % 16) * 16).astype("uint8")[:, :, None], 3, axis=2)
        image = Sample(Picture(rgb, {"color_space": "RGB"}), pre_cropped=True)
        raw = (
            (12000 * np.sin(2 * np.pi * 440 * np.arange(16000) / 16000))
            .astype("<i2")
            .tobytes()
        )
        audio = Sample(raw, pcm=(16000, 1, "s16le"))
        video = Sample(
            ((t, Raster(rgb)) for t in (0, 100000, 200000)), pre_cropped=True
        )
        r = sdk.analyze_multimodal(image=image, audio=audio, video=video)
        if r.processing["errors"] or not all(
            r.modalities[k]["evidence"] for k in ("vision", "audio", "video")
        ):
            return 3
        print(r.status, r.estimated_signals["category"])
        if next(sdk.process_batch([Job("one", image=image)])).error:
            return 4
        async with sdk.create_stream_session() as stream:
            event = await stream.submit_audio(audio)
            if not event.modalities["audio"]["evidence"]:
                return 5
        if sdk.analyze_multimodal(image=b"invalid").status != "FAILED":
            return 6
        return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Provide a relative model directory")
    try:
        raise SystemExit(asyncio.run(main(sys.argv[1])))
    except ERSError as exc:
        raise SystemExit(exc.code) from None

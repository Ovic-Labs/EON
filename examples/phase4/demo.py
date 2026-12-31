"""Run from repository root with scripts and benchmarks on PYTHONPATH."""
import asyncio

from eon_ers.multimodal import LOW_LATENCY, Sample
from evaluate_fusion import loaded
from phase4 import sources


async def main():
    image, audio, raster = sources()
    with loaded() as sdk:
        frames = ((i * 100000, raster) for i in range(4))
        result = sdk.analyze_multimodal(
            image=image, audio=audio, video=Sample(frames, pre_cropped=True)
        )
        print(result.decision())
        assert result.status == "COMPLETED"
        session = sdk.create_stream_session(LOW_LATENCY)
        await session.start()
        try:
            await session.submit_audio(audio)
            partial = await session.submit_video(image)
            print(partial.decision())
            assert partial.fusion["used"] == ["audio", "video"]
        finally:
            await session.stop()


if __name__ == "__main__":
    asyncio.run(main())

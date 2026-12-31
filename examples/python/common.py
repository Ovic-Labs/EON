from eon_ers import ERS
from eon_ers.multimodal import Sample
from phase4 import sources


async def stream(sdk, image, audio):
    async with sdk.create_stream_session() as session:
        await session.submit_audio(audio)
        print((await session.submit_video(image)).decision())


class Status:
    name = "status"
    version = "1.0.0"
    capability = "export"

    def transform(self, payload):
        return payload["status"]


def loaded():
    sdk = ERS.load("examples/contracts/profile.json")
    for model in sdk.catalog.list():
        sdk.activate(model["model_id"], experimental=True)
    return sdk


def inputs():
    image, audio, raster = sources()
    return (
        image,
        audio,
        Sample(((i * 100000, raster) for i in range(4)), pre_cropped=True),
    )

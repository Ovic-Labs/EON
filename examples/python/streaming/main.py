import asyncio

from common import inputs, loaded, stream

with loaded() as sdk:
    image, audio, frames = inputs()
    asyncio.run(stream(sdk, image, audio))

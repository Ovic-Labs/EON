from common import inputs, loaded

with loaded() as sdk:
    image, audio, frames = inputs()
    print(sdk.analyze_multimodal(video=frames).decision())

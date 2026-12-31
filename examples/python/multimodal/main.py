from common import inputs, loaded

with loaded() as sdk:
    image, audio, frames = inputs()
    print(sdk.analyze_multimodal(image=image, audio=audio, video=frames).decision())

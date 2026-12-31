from common import inputs, loaded

with loaded() as sdk:
    image, audio, frames = inputs()
    print(sdk.analyze_image(image.data, pre_cropped=True).as_dict())

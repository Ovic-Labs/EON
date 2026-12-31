from common import Status, inputs, loaded
from eon_ers.extensions import apply

with loaded() as sdk:
    image, audio, frames = inputs()
    print(apply(Status(), sdk.analyze_multimodal(image=image)))

from common import inputs, loaded

with loaded() as sdk:
    image, audio, frames = inputs()
    print(sdk.analyze_audio(audio.data, pcm=audio.pcm).as_dict())

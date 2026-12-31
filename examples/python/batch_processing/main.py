from common import inputs, loaded
from eon_ers.batch import Job

with loaded() as sdk:
    image, audio, frames = inputs()
    for row in sdk.process_batch([Job("a", image=image), Job("b", audio=audio)]):
        print(row.index, row.status)

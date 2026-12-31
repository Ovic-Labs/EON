import json

from eon_ers import ERS

with ERS.load() as sdk:
    print(json.dumps(sdk.health()))

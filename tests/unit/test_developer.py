import json
from pathlib import Path

from eon_ers import ERS
from jsonschema import validate


def test_health():
    with ERS() as e:
        assert e.loaded_models() == []
        validate(
            e.health(), json.loads(Path("schemas/sdk/health.schema.json").read_text())
        )
        e.unload_model("audio")
    assert e.health()["state"] == "STOPPED"

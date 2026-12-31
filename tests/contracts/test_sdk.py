import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator


@pytest.mark.parametrize("kind", ["profile", "event", "request"])
def test_examples(kind):
    validator = Draft202012Validator(
        json.loads(Path(f"schemas/sdk/{kind}.schema.json").read_text())
    )
    for valid in [True, False]:
        record = json.loads(
            Path(
                f"examples/contracts/{kind}{'' if valid else '-invalid'}.json"
            ).read_text()
        )
        assert validator.is_valid(record) == valid

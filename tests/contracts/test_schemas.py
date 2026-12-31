import json
from pathlib import Path

import pytest
from eon_ers import State, errors
from jsonschema import Draft202012Validator as Schema


def load(path):
    return json.loads(Path(path).read_text())


@pytest.mark.parametrize("file", sorted(Path("schemas").rglob("*.json")))
def test_meta(file):
    Schema.check_schema(load(file))


def test_registry():
    registry = load("interfaces/common/v1.json")
    assert (
        list(State)
        == registry["states"]
        == load("schemas/runtime/state.schema.json")["enum"]
    )
    check = Schema(load("schemas/errors/error.schema.json"))
    for category, code in registry["errors"].items():
        obj = getattr(errors, category)("diagnostic").as_dict()
        check.validate(obj)
        assert obj["code"] == code
        assert not check.is_valid({**obj, "code": "ERS_000"})


def test_defaults():
    spec = load("schemas/configuration/config.schema.json")
    assert {key: rule["default"] for key, rule in spec["properties"].items()} == load(
        "configs/default/config.json"
    )
    for file in Path("configs").glob("*/*.json"):
        Schema(spec).validate(load(file))


def test_unavailable():
    check = Schema(load("schemas/output/result.schema.json"))
    value = dict(
        schema_version="1.0.0",
        status="not_implemented",
        prediction=None,
        confidence=None,
        uncertainty=None,
        modalities=[],
        input_quality=None,
        model=None,
        timestamp=None,
        metadata={},
    )
    check.validate(value)
    for k in ("prediction", "confidence", "metadata"):
        assert not check.is_valid({**value, k: 1})


def test_service():
    spec = load("packages/ers-api/openapi.json")
    assert spec["paths"] == {}
    for ref in spec["components"]["schemas"].values():
        assert (Path("packages/ers-api") / ref["$ref"]).is_file()

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator


def validator(name):
    return Draft202012Validator(
        json.loads(Path(f"schemas/input/{name}.schema.json").read_text())
    )


@pytest.mark.parametrize(
    ("name", "fields"),
    [
        ("image", dict(width=2, height=3, color_format="RGB", pixel_format="uint8")),
        (
            "audio",
            dict(sample_rate=8000, channels=1, sample_format="s16le", duration_ms=2),
        ),
        ("video", dict(width=3, height=2, clock_id="clock", offset_us=0, fps=30)),
    ],
)
def test_file(name, fields):
    check = validator(name)
    value = dict(
        schema_version="1.0.0",
        source_id="local",
        timestamp_us=0,
        byte_length=32,
        path="a/b.dat",
        kind="file",
        **fields,
    )
    check.validate(value)
    for invalid in (
        {"byte_length": 67108865},
        {"timestamp_us": -1},
        {"path": "../x.dat"},
        {"path": "C:/x.dat"},
        {"buffer_id": "extra"},
        {next(iter(fields)): 0},
    ):
        assert not check.is_valid({**value, **invalid})


def test_missing_streams():
    check = validator("multimodal")
    value = dict(
        schema_version="1.0.0",
        clock_id="clock",
        max_skew_us=5,
        audio={"missing": True},
        video={"missing": True},
    )
    assert not check.is_valid(value)
    value["video"] = dict(
        missing=False,
        source_id="stream",
        timestamp_us=0,
        quality=0.5,
        provenance="local",
    )
    check.validate(value)

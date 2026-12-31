import json
from importlib.resources import files
from pathlib import Path

import numpy as np
import pytest
from eon_ers.engine.metrics import metrics
from eon_ers.engine.registry import load_model
from eon_ers.errors import ModelUnavailableError
from jsonschema import validate


def test_label_registry():
    entries = json.loads(
        files("eon_ers.engine").joinpath("taxonomy.json").read_text(encoding="utf8")
    )
    validate(
        entries,
        json.loads(Path("schemas/recognition/taxonomy.schema.json").read_text()),
    )
    assert len(set(row["id"] for row in entries)) == len(entries)
    for kind in ("vision", "audio"):
        for role in ("class", "abstention", "fixture"):
            assert any(
                label["modality"] == kind and label["role"] == role for label in entries
            )


def test_scores():
    report = metrics(
        np.array([[0.9, 0.1], [0.8, 0.2], [0.25, 0.75]]),
        np.array([0, 1, 1]),
        ("a", "b"),
    )
    assert report["confusion"] == [[1, 0], [1, 1]]
    assert report["macro_f1"] == pytest.approx(2 / 3)
    assert report["balanced_accuracy"] == 0.75
    assert report["ece"] == pytest.approx((0.1 + 0.8 + 0.25) / 3)


def test_large_artifact(tmp_path):
    model = tmp_path / "huge.eon"
    model.write_bytes(bytes(2000001))
    with pytest.raises(ModelUnavailableError):
        load_model(model, "bad", experimental=True)

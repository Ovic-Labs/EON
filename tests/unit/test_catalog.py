import shutil
from pathlib import Path

import pytest
from eon_ers import ERS, errors
from eon_ers.catalog import FIXTURES
from eon_ers.wire import validate


def test_models(tmp_path, monkeypatch):
    shutil.copytree("tests/models/registry", tmp_path / "models")
    monkeypatch.chdir(tmp_path)
    e = ERS(model_directory="models")
    assert len(e.catalog.list()) == 2
    for x in e.catalog.list():
        validate("model", x)
        assert x["stage"] == "TRAINED"
    for r in FIXTURES:
        with pytest.raises(errors.ModelUnavailableError):
            e.activate(r.model_id)
        e.activate(r.model_id, experimental=True)
        assert e.loaded_models()
        e.unload_model(r.modality)
        p = Path("models") / r.model_id / r.version / "weights.eon"
        p.write_bytes(p.read_bytes()[:-1])
        assert e.catalog.inspect(r.model_id)["stage"] == "UNAVAILABLE"
        with pytest.raises(errors.ModelUnavailableError):
            e.activate(r.model_id, experimental=True)
    assert not e.loaded_models()

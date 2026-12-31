import json

from eon_ers.cli import main


def test_missing_registry(capsys, monkeypatch):
    monkeypatch.delenv("ERS_MODEL_DIRECTORY", raising=False)
    assert main(["doctor", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["issues"]


def test_loaded_doctor(capsys):
    assert (
        main(
            ["--experimental", "--config", "deployment/profiles/offline.json", "doctor"]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["inference_ready"]
    assert report["health"]["loaded"] == ["audio", "vision"]
    assert set(report["available_modalities"]) == {"vision", "audio", "video"}

import json

import pytest
from eon_ers.cli import main
from eon_ers.wire import validate


@pytest.mark.parametrize(
    "cmd",
    [
        "version",
        "doctor",
        "benchmark",
        "config validate configs/default/config.json",
        "models list",
        "models inspect ers-vision-synthetic",
    ],
)
def test_cli(cmd, capsys):
    assert (
        main(["--config", "examples/contracts/profile.json", *cmd.split(), "--json"])
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    if cmd == "doctor":
        validate("diagnostics", data)
        assert "tests/models" not in str(data)


@pytest.mark.parametrize(
    "cmd",
    [
        "models inspect secret",
        "config validate secret",
        "analyze audio secret",
        "--experimental analyze multimodal",
        "invalid secret",
    ],
)
def test_cli_bad(cmd, capsys):
    assert main(["--json", *cmd.split()]) == 2
    msg = capsys.readouterr().err
    assert "secret" not in msg and json.loads(msg)["code"].startswith("ERS_")


@pytest.mark.parametrize("kind", ["image", "audio", "video", "multimodal"])
def test_cli_analysis(kind, tmp_path, monkeypatch, capsys):
    import shutil

    from media.fixtures import movie, picture, waveform

    shutil.copytree("tests/models/registry", tmp_path / "registry")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ERS_MODEL_DIRECTORY", "registry")
    paths = dict(image="icon.png", audio="tone.wav", video="clip.mkv")
    for k, fn in zip(paths, [picture, waveform, movie], strict=True):
        from pathlib import Path

        Path(paths[k]).write_bytes(fn())
    args = (
        [paths[kind]]
        if kind in paths
        else ["--image", paths["image"], "--audio", paths["audio"]]
    )
    assert main(["--experimental", "--json", "analyze", kind, *args]) == 0
    obj = json.loads(capsys.readouterr().out)
    if kind == "video":
        assert obj["results"]
    else:
        validate("estimate" if kind == "multimodal" else "result", obj)

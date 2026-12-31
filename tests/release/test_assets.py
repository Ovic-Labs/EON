"""Failure cases for release metadata, independent of installed SDK packages."""

import importlib
import json
from pathlib import Path

import pytest


def test_detached_pin(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path("scripts").resolve()))
    seal = importlib.import_module("seal")
    monkeypatch.chdir(tmp_path)
    seal.checks.parent.mkdir(parents=True)
    payload = seal.root / "example.zip"
    payload.write_bytes(b"test")
    entries = seal.assets()
    seal.checks.write_bytes(seal.sums(entries))
    seal.manifest.write_text(
        json.dumps(dict(channel="internal", version=seal.version, files=entries))
    )
    pin = seal.sha(seal.manifest)
    assert seal.verify(pin) == 1
    with pytest.raises(ValueError):
        seal.verify("0" * 64)
    payload.write_bytes(b"changed")
    with pytest.raises(ValueError):
        seal.verify(pin)
    payload.write_bytes(b"test")
    (seal.root / "extra.zip").touch()
    with pytest.raises(ValueError):
        seal.verify(pin)


def test_tag(monkeypatch):
    monkeypatch.syspath_prepend(str(Path("scripts").resolve()))
    from version_gate import check_version

    v = check_version()
    assert check_version("v" + v) == v
    with pytest.raises(ValueError):
        check_version("v" + v + "-preview")

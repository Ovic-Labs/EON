import asyncio
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from eon_ers import ERS
from eon_ers.errors import (
    ConfigurationError,
    InvalidInputError,
    ModelUnavailableError,
    ResourceError,
)
from eon_ers.media import Context, File
from eon_ers.multimodal import Options, Sample
from eon_ers.operations import Runtime
from eon_ers.retention import ResultStore

PROFILE = "examples/contracts/profile.json"


@pytest.mark.parametrize("path", sorted(Path("deployment/profiles").glob("*.json")))
def test_readiness(path):
    w = Runtime(str(path))
    assert not w.health()["ready"]
    with pytest.raises(ModelUnavailableError):
        w.start()
    assert w.health()["state"] == "FAILED" and not w.health()["models"]
    w.start(experimental=True)
    assert w.health()["ready"]
    w.stop()
    w.stop()
    assert not w.health()["live"]


def test_admission(monkeypatch, capsys):
    with pytest.raises(ConfigurationError):
        Runtime(PROFILE, ())
    w = Runtime(PROFILE)
    w.start(experimental=True)
    entered = threading.Event()
    proceed = threading.Event()
    original = ERS.analyze_multimodal

    def blocked(self, **kwargs):
        entered.set()
        assert proceed.wait(5)
        return original(self, **kwargs)

    monkeypatch.setattr(ERS, "analyze_multimodal", blocked)
    with ThreadPoolExecutor(4) as pool:
        first = pool.submit(w.analyze, image=b"private")
        assert entered.wait(5)
        assert w.health()["state"] == "RUNNING"
        for f in [pool.submit(w.analyze) for _ in range(100)]:
            with pytest.raises(ResourceError):
                f.result()
        with pytest.raises(ResourceError):
            w.stop(cancel=True, timeout=0)
        assert w.health()["state"] == "SHUTTING_DOWN"
        proceed.set()
        assert first.result().status == "CANCELLED"
    assert w.health()["metrics"]["rejected"] == 100
    assert w.health()["state"] == "STOPPED"
    w.start(experimental=True)
    w.analyze(audio=b"private")
    assert w.health()["state"] == "DEGRADED"
    w.stop()
    assert "private" not in capsys.readouterr().err


def test_stream_interrupt():
    async def run():
        with ERS.load(PROFILE) as sdk:
            s = sdk.create_stream_session(Options(capacity=1))
            await s.start()
            f = s.submit("audio", Sample(b"x"))
            with pytest.raises(ResourceError):
                s.submit("audio", Sample(b"x", timestamp_us=1))
            assert s.rejected == 1
            close = asyncio.create_task(s.stop())
            await asyncio.sleep(0)
            close.cancel()
            await asyncio.gather(close, return_exceptions=True)
            await asyncio.wait_for(s.stop(), 5)
            assert f.done() and not s.cache and s.latest is None
            await asyncio.gather(f, return_exceptions=True)

    asyncio.run(run())


def test_trust(tmp_path, monkeypatch):
    shutil.copytree("tests/models/registry", tmp_path / "registry")
    monkeypatch.chdir(tmp_path)
    with ERS(model_directory="registry") as sdk:
        for m in Path("registry").rglob("manifest.json"):
            m.write_bytes(m.read_bytes() + b" ")
            with pytest.raises(ModelUnavailableError):
                sdk.activate(m.parent.parent.name, experimental=True)
        assert not sdk.loaded_models()


def test_retention(tmp_path):
    store = ResultStore(tmp_path)
    with store.temporary([]) as path:
        assert path.is_file()
    assert not path.exists()
    with pytest.raises(InvalidInputError):
        store.delete("../x")
    with pytest.raises(ValueError):
        store.persist(map(int, ["bad"]))
    assert not list(tmp_path.iterdir())
    key = store.persist([])
    edited = tmp_path / (key + ".jsonl")
    edited.write_bytes(b"x")
    with pytest.raises(InvalidInputError):
        store.delete(key)
    assert edited.exists()


@pytest.mark.parametrize(
    "name,mime", [("x.jpg", None), ("x.png", "audio/wav"), ("x.dat", "video/mp4")]
)
def test_spoof(tmp_path, name, mime):
    (tmp_path / name).write_bytes(b"\x89PNG\r\n\x1a\n")
    with pytest.raises(InvalidInputError):
        File(tmp_path, name, mime).read(Context())

import pytest
from eon_ers import ERS, errors


def test_profile(monkeypatch):
    monkeypatch.setenv("ERS_TIMEOUT_MS", "8888")
    with ERS.load("examples/contracts/profile.json", thread_count=2) as sdk:
        assert sdk.config.timeout_ms == 30000 and sdk.config.thread_count == 2
        assert sdk.create_stream_session().options.capacity == 2
    assert ERS.load("configs/default/config.json").config.device == "cpu"


@pytest.mark.parametrize(
    "raw",
    [
        '{"a":1}',
        '{"device":"cpu","device":"cpu"}',
        "[]",
        '{"schema_version":"3"}',
        '{"schema_version":"1.0.0","multimodal":{"frames":0}}',
        '{"auto_start":false}',
    ],
)
def test_invalid(tmp_path, raw):
    p = tmp_path / "cfg.json"
    p.write_text(raw)
    with pytest.raises(errors.ConfigurationError):
        ERS.load(p)

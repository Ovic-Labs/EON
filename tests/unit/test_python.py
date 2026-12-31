import json

import pytest
from eon_ers import ERS, ERSConfig, State
from eon_ers.errors import ConfigurationError, RuntimeError, UnsupportedOperationError


@pytest.mark.parametrize(
    "options",
    [
        {"device": "cuda"},
        {"thread_count": True},
        {"retain_inputs": 0},
        {"timeout_ms": 0},
        {"model_directory": "../bad"},
        {"unknown": "secret"},
    ],
)
def test_reject(options):
    with pytest.raises(ConfigurationError) as failure:
        ERS(**options)
    assert failure.value.as_dict()["code"] == "ERS_002"


def test_lifetime(capsys):
    with (
        pytest.raises(UnsupportedOperationError),
        ERS(log_level="DEBUG", auto_start=False) as sdk,
    ):
        assert sdk.state == State.UNINITIALIZED
        sdk.initialize()
        assert sdk.state == State.READY
        sdk.recognize("secret")
    sdk.close()
    assert sdk.state == State.STOPPED
    with pytest.raises(RuntimeError):
        sdk.initialize()
    lines = capsys.readouterr().err
    assert "secret" not in lines
    assert [json.loads(line)["state"] for line in lines.splitlines()] == [
        "INITIALIZING",
        "READY",
        "STOPPING",
        "STOPPED",
    ]


def test_precedence(monkeypatch):
    monkeypatch.setenv("ERS_PROFILE", "testing")
    monkeypatch.setenv("ERS_TIMEOUT_MS", "123")
    assert ERSConfig.resolve().timeout_ms == 123
    assert ERS(timeout_ms=456).config.timeout_ms == 456

import json
import os
import subprocess
from dataclasses import asdict
from pathlib import Path

import eon_ers as sdk
import pytest
from eon_ers import errors

registry = json.loads(Path("interfaces/common/v1.json").read_text())
defaults = json.loads(Path("configs/default/config.json").read_text())
schema = json.loads(Path("schemas/configuration/config.schema.json").read_text())
cases = [
    {},
    {"profile": "development"},
    {"profile": "testing"},
    {"profile": "testing", "timeout_ms": "22"},
    {"profile": "bad"},
    {
        "model_id": "m-1",
        "model_directory": "abc/one",
        "thread_count": "2",
        "max_input_bytes": "256",
        "log_level": "INFO",
    },
    {"model_directory": "../private"},
    {"model_id": "x" * 65},
    {"device": "cuda"},
    {"processing_mode": "async"},
    {"api_enabled": "true"},
    {"retain_inputs": "true"},
    {"retain_inputs": "false"},
    {"log_level": "trace"},
    {"thread_count": "01"},
    {"timeout_ms": "1.0"},
]
for name, rule in schema["properties"].items():
    if "minimum" in rule:
        for bound in (
            rule["minimum"] - 1,
            rule["minimum"],
            rule["maximum"],
            rule["maximum"] + 1,
        ):
            cases.append({name: str(bound)})


@pytest.mark.parametrize("changes", cases)
def test_equivalence(changes, monkeypatch):
    from jsonschema import Draft202012Validator

    for key in tuple(os.environ):
        if key.startswith("ERS_"):
            monkeypatch.delenv(key)
    profile = changes.get("profile", "default")
    expected = defaults.copy()
    if profile in ("development", "testing"):
        expected.update(json.loads(Path(f"configs/{profile}/config.json").read_text()))
    for key, raw in changes.items():
        monkeypatch.setenv("ERS_" + key.upper(), raw)
        if key != "profile":
            expected[key] = (
                int(raw)
                if raw.isdecimal() and not raw.startswith("0")
                else False
                if raw == "false"
                else raw
            )
    valid = profile in ("development", "testing", "default") and Draft202012Validator(
        schema
    ).is_valid(expected)
    reference = (
        {
            "version": Path("VERSION").read_text().strip(),
            "schema": registry["version"],
            "config": expected,
            "errors": list(registry["errors"].values()),
        }
        if valid
        else {"error": "ERS_002"}
    )
    try:
        with sdk.ERS() as instance:
            actual = {
                "version": sdk.__version__,
                "schema": sdk.SCHEMA_VERSION,
                "config": asdict(instance.config),
                "errors": [getattr(errors, k).code for k in registry["errors"]],
            }
    except errors.ConfigurationError as exc:
        actual = {"error": exc.code}
    assert actual == reference
    for command in (
        ["node", "tests/compatibility/probe.mjs", *registry["errors"]],
        [
            os.getenv("PROBE_DIR", "build/cpp")
            + "/probe"
            + (".exe" if os.name == "nt" else "")
        ],
    ):
        result = subprocess.run(
            command, check=True, capture_output=True, text=True, timeout=15
        )
        assert json.loads(result.stdout) == reference
        logs = [json.loads(line) for line in result.stderr.splitlines()]
        states = (
            {
                "DEBUG": ["INITIALIZING", "READY", "STOPPING", "STOPPED"],
                "INFO": ["READY", "STOPPED"],
            }.get(expected["log_level"], [])
            if valid
            else []
        )
        assert [line["state"] for line in logs] == states
        assert all(set(line) == {"event", "state", "level", "device"} for line in logs)

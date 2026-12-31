import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest
from eon_ers.engine.registry import load_model
from jsonschema import validate


@pytest.mark.parametrize("kind", ["audio", "vision"])
def test_portable_network(kind):
    path = Path(
        "tests/models/registry", f"ers-{kind}-synthetic", "0.1.0", "weights.eon"
    )
    pin = json.loads(path.with_name("manifest.json").read_text())["sha256"]
    net = load_model(path, pin, experimental=True)
    cpp = [
        os.getenv("PROBE_DIR", "build/cpp")
        + "/network"
        + (".exe" if os.name == "nt" else "")
    ]
    node = ["node", "tests/compatibility/network.mjs"]
    schema = json.loads(Path("schemas/recognition/result.schema.json").read_text())
    for x, q in (
        (net.centers[0], 1.0),
        (net.centers[2], 0.8),
        (np.zeros(256), 0.9),
        (net.centers[1], 0.0),
    ):
        py = net.predict(x[None, :], [q], [123])[0].as_dict()
        validate(py, schema)
        payload = " ".join(map(str, [q, 123, *x]))

        def run(cmd, values=payload):
            return json.loads(
                subprocess.check_output(
                    [*cmd, path, pin, "1"], input=values, text=True, timeout=20
                )
            )

        native = run(cpp)
        js = run(node)["result"]
        validate(js, schema)
        assert js["model"] == py["model"]
        assert js["metadata"]["labels"] == py["metadata"]["labels"]
        assert js["metadata"]["sha256"] == pin
        assert native["model_id"] == py["model"]["model_id"]
        assert native["model_version"] == py["model"]["model_version"]
        assert native["modality"] == js["modality"] == kind
        assert (
            native["status"]
            == js["uncertainty"]["status"]
            == py["uncertainty"]["status"]
        )
        assert js["prediction"] == py["prediction"]
        assert native["label"] == (py["prediction"] or {}).get("label_id", "")
        assert (
            native["timestamp"] == js["timestamp_us"] == 123
            and native["quality"] == js["input_quality"] == q
        )
        for probs in (native["probabilities"], js["metadata"]["probabilities"]):
            np.testing.assert_allclose(
                probs, py["metadata"]["probabilities"], atol=1e-10
            )
        if q:
            assert native["confidence"] == pytest.approx(py["confidence"])
            assert js["confidence"] == pytest.approx(py["confidence"])
            assert native["entropy"] == pytest.approx(
                py["uncertainty"]["entropy"], abs=1e-10
            )
    for cmd in (cpp, node):
        for digest, val, code in [(pin, "2", "ERS_001"), ("0" * 64, "1", "ERS_005")]:
            proc = subprocess.run(
                [*cmd, path, digest, "1"],
                input=val + " 100 " + "0 " * 256,
                text=True,
                capture_output=True,
                timeout=20,
            )
            assert proc.returncode == 5 and proc.stderr.strip() == code

import json
import os
import subprocess
from pathlib import Path

import numpy as np
from eon_ers import ERS
from eon_ers.catalog import FIXTURES
from eon_ers.wire import dumps, loads, validate


def test_exports():
    sdk = ERS.load("examples/contracts/profile.json")
    health = sdk.health()
    ref = FIXTURES[0]
    sdk.activate(ref.model_id, experimental=True)
    row = sdk.analyze_batch("vision", np.zeros((1, 256)), [1.0], [1])[0]
    estimate = sdk.analyze_multimodal(image=row)
    assert (
        loads("estimate", dumps("estimate", estimate.as_dict())) == estimate.as_dict()
    )
    doc = loads("export", estimate.to_json())
    for cmd in [
        ["node", "tests/compatibility/developer.mjs"],
        [
            str(
                Path(os.getenv("PROBE_DIR", "build/cpp"))
                / ("developer.exe" if os.name == "nt" else "developer")
            )
        ],
    ]:
        a, b = subprocess.check_output(
            [*cmd, sdk.catalog.artifact(ref), ref.pin], text=True, timeout=30
        ).splitlines()
        actual = json.loads(a)
        validate("health", actual)
        assert actual == {**health, "media": False}
        out = loads("export", b)
        assert doc["decision"] == out["decision"]
        assert doc["evidence"][0]["model"] == out["evidence"][0]["model"]
        np.testing.assert_allclose(
            doc["evidence"][0]["metadata"]["probabilities"],
            out["evidence"][0]["metadata"]["probabilities"],
        )

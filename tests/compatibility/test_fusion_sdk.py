import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from eon_ers import ERS
from eon_ers.multimodal import Options
from eon_ers.multimodal.normalize import MAPPING
from eon_ers.multimodal.request import KINDS, STRATEGIES
from jsonschema import validate


@pytest.mark.parametrize(
    "case",
    [*STRATEGIES, "conflict", "missing_audio", "offset", "empty", "single", "unstable"],
)
def test_portable_decisions(case):
    strategy = case if case in STRATEGIES else "full"
    sdk = ERS()
    args = []
    for k, (pin, _, _) in MAPPING.items():
        path = Path("tests/models/registry") / f"ers-{k}-synthetic/0.1.0/weights.eon"
        sdk.load_model(path, pin, experimental=True)
        args.extend([path, pin])
    events = [
        (0, 0, 0, 0.7),
        (1, 0 if case == "conflict" else 2, 1000000 if case == "offset" else 0, 1.0),
        (2, 0, 0, 0.9),
        (2, 2 if case == "unstable" else 0, 300000, 0.8),
    ]
    if case == "single":
        events = events[:1]
    if case == "missing_audio":
        events.pop(1)
    rows = [[], [], []]
    lines = []
    for k, i, t, q in events:
        net = sdk._network("audio" if k == 1 else "vision")
        x = net.centers[i]
        if case == "empty":
            q = 0.0
        r = net.predict(x[None, :], [q], [t])[0]
        rows[k].append(replace(r, modality=KINDS[k]))
        lines.append(" ".join(map(str, [k, q, t, *x])))
    result = sdk.analyze_multimodal(
        image=rows[0][0],
        audio=rows[1][0] if rows[1] else None,
        video=rows[2] or None,
        options=Options(strategy=strategy),
    )
    d = result.decision()
    schema = json.loads(Path("schemas/multimodal/decision.schema.json").read_text())
    validate(d, schema)

    def run(cmd):
        return json.loads(
            subprocess.check_output(
                [*cmd, *args, strategy], input="\n".join(lines), text=True, timeout=30
            )
        )

    cpp = run(
        [
            os.getenv("PROBE_DIR", "build/cpp")
            + "/fusion"
            + (".exe" if os.name == "nt" else "")
        ]
    )
    js = run(["node", "tests/compatibility/fusion.mjs"])
    validate({k: js[k] for k in d}, schema)
    for k in ("status", "category", "conflict", "strategy"):
        assert js[k] == d[k]
    assert cpp[:3] == [d["status"], d["category"], d["conflict"]]
    for values in [cpp[3:], js["weights"] + js["scores"]]:
        np.testing.assert_allclose(values, d["weights"] + d["scores"], atol=1e-10)

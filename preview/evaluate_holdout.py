"""Offline score evaluation for reviewed, participant-separated cue response records."""

import json
import sys
from pathlib import Path

import numpy as np
from eon_ers.cues import SPECS
from eon_ers.engine.metrics import metrics, softmax
from eon_ers.media.common import check

from preview.contract import digest, validate_measurements


def evaluate(manifest, kind):
    check(kind in ("vision", "audio"))
    labels = tuple(SPECS[kind]["labels"])
    check(manifest["rights_reviewed"] is True and bool(manifest["approval_reference"]))
    excluded = set(manifest["development_groups"])
    check(bool(excluded) and all(digest(x) for x in excluded))
    seen = set()
    config = None
    outputs = []
    targets = []
    accepted = []
    total = 0
    for row in manifest["holdout"]:
        group = row["group_hash"]
        check(digest(group) and group not in excluded)
        check(row["reference"] in labels)
        response = row["response"]
        validate_measurements(response)
        check(
            response["mode"] == "EXPERIMENTAL_CUES" and response["requested"] == [kind]
        )
        check(response["model_artifact_sha256"][kind] == SPECS[kind]["pin"])
        config = config or response["config_sha256"]
        check(response["config_sha256"] == config)
        identity = response["input_sha256"][kind]
        check(identity not in seen)
        seen.add(identity)
        total += 1
        [r] = response["estimate"]["modalities"][kind]["evidence"]
        if not r["scores"]:
            continue
        check(set(r["raw_logits"]) == set(labels))
        p = softmax(np.array([[r["raw_logits"][k] for k in labels]], float))[0]
        check(bool(np.allclose(p, [r["scores"][k] for k in labels], atol=1e-7)))
        if r["prediction"]:
            check(r["prediction"]["label_id"] == labels[int(p.argmax())])
        outputs.append(p)
        targets.append(labels.index(row["reference"]))
        accepted.append(bool(r["prediction"]))
    check(total > 0)
    selected = np.asarray(accepted, bool)
    y = np.asarray(targets, dtype=np.int64)
    probs = np.asarray(outputs)
    return dict(
        model=kind,
        config_sha256=config,
        calibration="UNVALIDATED",
        total=total,
        scored=len(outputs),
        coverage=sum(accepted) / total,
        all_scored=metrics(probs, y, labels) if outputs else None,
        accepted_only=metrics(probs[selected], y[selected], labels)
        if any(accepted)
        else None,
    )


if __name__ == "__main__":
    file = Path(sys.argv[2])
    check(file.stat().st_size <= 128 * 1024 * 1024)
    print(
        json.dumps(
            evaluate(json.loads(file.read_text(encoding="utf8")), sys.argv[1]),
            indent=2,
            allow_nan=False,
        )
    )

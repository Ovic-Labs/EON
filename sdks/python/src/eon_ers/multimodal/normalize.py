from math import log
from typing import Any

from ..engine.decision import Result
from ..media.common import check, integer
from .request import KINDS

CATEGORIES = ("fixture_up", "fixture_level", "fixture_down")
# Map from common order to native label indices.
MAPPING = {
    "vision": (
        "ff4d93723e592826dc54e8f8291fe39ee4a052a5b8403cc0617f7aa0ced1982e",
        ["icon_up", "icon_flat", "icon_down"],
        [0, 1, 2],
    ),
    "audio": (
        "f3bcea263647cb00a3ba3b291d5e25180a4ef5ed6d96d54757b82357d86dbdf4",
        ["tone_down", "tone_level", "tone_up"],
        [2, 1, 0],
    ),
}


def unit(x: Any) -> bool:
    return type(x) in (int, float) and 0 <= x <= 1


def normalize(r: Result, k: str) -> list[float]:
    check(
        isinstance(r, Result)
        and k in KINDS
        and r.modality == k
        and r.schema_version == "1.0.0"
    )
    base = "audio" if k == "audio" else "vision"
    pin, labels, order = MAPPING[base]
    integer(r.timestamp_us)
    if r.end_us is not None:
        check(
            k == "audio"
            and integer(r.end_us) > r.timestamp_us
            and r.end_us - r.timestamp_us <= 4000000
        )
    if r.frame_index is not None:
        check(k == "video" and integer(r.frame_index) >= 0)
    m, u = r.metadata, r.uncertainty
    check(
        type(m) is dict
        and type(u) is dict
        and unit(r.input_quality)
        and r.model
        == dict(
            model_id="ers-" + base + "-synthetic",
            model_version="0.1.0",
            stage="TRAINED",
        )
    )
    p = m.get("probabilities")
    check(
        type(p) is list
        and len(p) in (0, 3)
        and m
        == dict(
            sha256=pin,
            labels=labels,
            probabilities=p,
            scope="synthetic",
            taxonomy_version="1.0.0",
        ),
        "Unsupported mapping or model",
    )
    check(
        set(u) == {"calibration", "status", "entropy"}
        and u["calibration"] == "experimental_temperature"
    )
    accepted = u["status"] == "accepted"
    check(r.status == ("success" if accepted else "abstained"))
    if not p:
        check(
            u["status"] == "insufficient_evidence"
            and r.confidence is None
            and r.prediction is None
            and u["entropy"] is None
        )
        return []
    check(
        all(unit(v) for v in p)
        and abs(sum(p) - 1) < 1e-9
        and unit(r.confidence)
        and abs(max(p) - r.confidence) < 1e-9
    )
    entropy = -sum(v * log(v) for v in p if v) / log(3)
    check(
        unit(u["entropy"])
        and abs(u["entropy"] - entropy) < 1e-8
        and u["status"] in ("accepted", "unknown", "ambiguous")
    )
    check(
        r.prediction == (dict(label_id=labels[p.index(max(p))]) if accepted else None)
    )
    if accepted:
        check(
            r.input_quality >= 0.15
            and max(p) >= (0.95 if base == "audio" else 0.6724688569243401)
            and max(p) - sorted(p)[1] >= 0.3
        )
    return [p[i] for i in order] if accepted else []

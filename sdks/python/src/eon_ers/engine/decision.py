from dataclasses import asdict, dataclass

import numpy as np

from ..media.common import Report, check, integer
from .data import Array, Corpus
from .metrics import loss, metrics, softmax
from .training import forward


@dataclass(frozen=True)
class Policy:
    temperature: float
    minimum: float
    margin: float
    radius: float
    quality: float

    def __post_init__(self) -> None:
        check(
            0.25 <= self.temperature <= 8
            and all(
                0 <= v <= 1
                for v in (self.minimum, self.margin, self.radius, self.quality)
            )
        )


def distance(x: Array, centers: Array) -> Array:
    return np.asarray(
        np.min(
            np.stack([np.sqrt(np.mean((x - c) ** 2, axis=1)) for c in centers]), axis=0
        ),
        dtype=float,
    )


def calibrate(c: Corpus, w: list[Array]) -> tuple[Policy, Array, Report]:
    tx, ty = c.partitions["train"]
    centers = np.stack([tx[ty == i].mean(axis=0) for i in range(len(c.labels))])
    x, y = c.partitions["calibration"]
    logits = forward(x, w)[2]
    temperature = float(
        min(np.geomspace(0.5, 4, 49), key=lambda t: loss(softmax(logits / t), y))
    )
    validation, vy = c.partitions["validation"]
    probs = softmax(forward(validation, w)[2] / temperature)
    correct = probs.argmax(1) == vy
    check(bool(correct.any()), "No correct validation examples")
    ranked = np.sort(probs[correct], axis=1)
    policy = Policy(
        temperature,
        float(np.clip(np.quantile(ranked[:, -1], 0.05), 0.5, 0.95)),
        float(np.clip(np.quantile(ranked[:, -1] - ranked[:, -2], 0.05), 0.03, 0.3)),
        float(
            min(1.0, np.quantile(distance(validation, centers), 0.99) * 1.15 + 0.001)
        ),
        0.15,
    )
    return (
        policy,
        centers,
        dict(
            before=metrics(softmax(logits), y, c.labels),
            after=metrics(softmax(logits / temperature), y, c.labels),
            policy=asdict(policy),
        ),
    )


@dataclass(frozen=True)
class Result:
    modality: str
    status: str
    prediction: dict[str, str] | None
    confidence: float | None
    uncertainty: Report
    model: Report
    input_quality: float
    timestamp_us: int
    metadata: Report
    end_us: int | None = None
    frame_index: int | None = None
    schema_version: str = "1.0.0"

    def as_dict(self) -> Report:
        return asdict(self)


def decide(
    p: Array,
    d: float,
    q: float,
    policy: Policy,
    labels: tuple[str, ...],
    model: Report,
    modality: str,
    digest: str,
    scope: str,
    stamp: int,
) -> Result:
    integer(stamp)
    check(0 <= q <= 1)
    top = int(p.argmax())
    confidence = float(p[top])
    gap = confidence - float(np.sort(p)[-2])
    entropy = float(
        np.clip(-np.sum(p * np.log(np.maximum(p, 1e-300))) / np.log(len(p)), 0, 1)
    )
    status = (
        "insufficient_evidence"
        if q < policy.quality or q == 0
        else "unknown"
        if d > policy.radius
        else "ambiguous"
        if gap < policy.margin
        else "unknown"
        if confidence < policy.minimum
        else "accepted"
    )
    insufficient = status == "insufficient_evidence"
    return Result(
        modality,
        "success" if status == "accepted" else "abstained",
        dict(label_id=labels[top]) if status == "accepted" else None,
        None if insufficient else confidence,
        dict(
            status=status,
            entropy=None if insufficient else entropy,
            calibration="experimental_temperature",
        ),
        model,
        q,
        stamp,
        dict(
            sha256=digest,
            labels=list(labels),
            probabilities=[] if insufficient else p.tolist(),
            scope=scope,
            taxonomy_version="1.0.0",
        ),
    )

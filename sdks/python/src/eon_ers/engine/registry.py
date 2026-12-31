"""Portable data-only CPU network. Trust pins must come from the caller."""

import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from ..errors import InvalidInputError, ModelUnavailableError
from ..media.common import Report, check, identifier
from .data import Array, Corpus
from .decision import Policy, Result, decide, distance
from .features import grid
from .metrics import softmax
from .training import forward, now, save, shapes


@dataclass
class Network:
    modality: str
    model_id: str
    version: str
    scope: str
    side: int
    labels: tuple[str, ...]
    policy: Policy
    centers: Array
    weights: list[Array]
    digest: str

    @property
    def metadata(self) -> Report:
        return dict(model_id=self.model_id, model_version=self.version, stage="TRAINED")

    def predict(
        self, x: Array, quality: list[float], timestamps: list[int]
    ) -> list[Result]:
        x = grid(x, self.side)
        check(len(quality) == len(timestamps) == len(x))
        p = softmax(forward(x, self.weights)[2] / self.policy.temperature)
        dist = distance(x, self.centers)
        return [
            decide(
                row,
                float(dist[i]),
                quality[i],
                self.policy,
                self.labels,
                self.metadata,
                self.modality,
                self.digest,
                self.scope,
                timestamps[i],
            )
            for i, row in enumerate(p)
        ]


def load_model(path: Path, pin: str, *, experimental: bool = False) -> Network:
    if experimental is not True:
        raise ModelUnavailableError(
            "No independently qualified model. Research opt-in required"
        )
    try:
        if not path.is_file() or path.is_symlink():
            raise ValueError
        with path.open("rb") as f:
            raw = f.read(2_000_001)
        if len(raw) > 2_000_000 or hashlib.sha256(raw).hexdigest() != pin:
            raise ValueError
        tokens = raw.decode("ascii").split()
        magic, kind, mid, ver, scope, side_s, count_s = tokens[:7]
        side, k = int(side_s), int(count_s)
        check(
            magic == "EON3"
            and kind in ("vision", "audio")
            and scope in ("research", "synthetic")
        )
        check(
            12 <= side <= 32
            and 2 <= k <= 32
            and bool(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", ver))
            and len(ver) <= 32
        )
        labels = tuple(identifier(v) for v in tokens[7 : 7 + k])
        check(len(set(labels)) == k)
        policy = Policy(*map(float, tokens[7 + k : 12 + k]))
        values = np.array(tokens[12 + k :], dtype=float)
        check(bool(np.all(np.abs(values) <= 100)))
        arrays = []
        for shape in [(k, side * side), *shapes(side, k)]:
            n = int(np.prod(shape))
            arrays.append(values[:n].reshape(shape))
            values = values[n:]
        check(not len(values))
        return Network(
            kind,
            identifier(mid),
            ver,
            scope,
            side,
            labels,
            policy,
            arrays[0],
            arrays[1:],
            pin,
        )
    except (OSError, ValueError, TypeError, InvalidInputError, OverflowError):
        raise ModelUnavailableError(
            "Check the trusted model version and checksum"
        ) from None


def publish(
    root: Path,
    c: Corpus,
    weights: list[Array],
    centers: Array,
    policy: Policy,
    training: Report,
    evaluation: Report,
    version: str = "0.1.0",
) -> tuple[Path, str]:
    check(bool(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)) and len(version) <= 32)
    scope = c.provenance["scope"]
    mid = identifier(f"ers-{c.modality}-{scope}")
    folder = root / mid / version
    folder.mkdir(parents=True, exist_ok=False)
    side = training["config"]["side"]
    header = [
        "EON3",
        c.modality,
        mid,
        version,
        scope,
        str(side),
        str(len(c.labels)),
        *c.labels,
    ]
    fields = [
        *map(str, asdict(policy).values()),
        *(format(v, ".17g") for a in [centers, *weights] for v in a.flat),
    ]
    blob = (" ".join(header + fields) + "\n").encode("ascii")
    digest = hashlib.sha256(blob).hexdigest()
    path = folder / "weights.eon"
    with path.open("xb") as file:
        file.write(blob)
    model = load_model(path, digest, experimental=True)
    save(
        folder / "manifest.json",
        dict(
            **model.metadata,
            architecture=training["architecture"],
            modality=c.modality,
            created_at=now(),
            dataset=c.provenance,
            license="internal research only, no redistribution approval",
            config=training["config"],
            labels=list(c.labels),
            policy=asdict(policy),
            evaluation=evaluation,
            sha256=digest,
            format="EON3",
            runtime="0.6.1 CPU",
        ),
    )
    return path, digest

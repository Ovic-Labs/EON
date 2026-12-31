"""Deterministic epoch seeds and immutable, non-executable checkpoints."""

import hashlib
import json
import math
import platform
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ..errors import ConfigurationError, InvalidInputError
from ..media.common import Report, check, identifier, integer
from ..media.validation import canonical
from .data import Array, Corpus
from .metrics import loss, metrics, softmax


@dataclass(frozen=True)
class Config:
    side: int = 16
    batch_size: int = 16
    epochs: int = 30
    lr: float = 0.04
    optimizer: str = "momentum"
    weight_decay: float = 0.0001
    augmentation: float = 0.0
    scheduler: str = "cosine"
    patience: int = 8
    seed: int = 31
    device: str = "cpu"

    def __post_init__(self) -> None:
        try:
            integer(self.side, 12, 32)
            integer(self.batch_size, 1, 256)
            integer(self.epochs, 1, 1000)
            integer(self.patience, 1, 1000)
            integer(self.seed, 0, 2**31 - 1)
            check(
                self.device == "cpu"
                and self.optimizer in ("sgd", "momentum")
                and self.scheduler in ("constant", "cosine")
            )
            check(
                all(
                    type(v) in (float, int) and math.isfinite(v)
                    for v in (self.lr, self.weight_decay, self.augmentation)
                )
            )
            check(
                0 < self.lr <= 1
                and 0 <= self.weight_decay <= 1
                and 0 <= self.augmentation <= 0.05
            )
        except InvalidInputError:
            raise ConfigurationError("Check training configuration") from None


def shapes(side: int, k: int) -> list[tuple[int, ...]]:
    return [(side * side, 32), (32,), (32, 16), (16,), (16, k), (k,)]


def forward(x: Array, w: list[Array]) -> tuple[Array, Array, Array]:
    a = np.maximum(0, x @ w[0] + w[1])
    b = np.maximum(0, a @ w[2] + w[3])
    return a, b, b @ w[4] + w[5]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save(path: Path, record: Report) -> str:
    data = canonical(record).encode()
    digest = hashlib.sha256(data).hexdigest()
    with path.open("xb") as file:
        file.write(data)
    return digest


def read(path: Path, digest: str) -> Report:
    with path.open("rb") as f:
        data = f.read(16_777_217)
    check(
        len(data) <= 16_777_216 and hashlib.sha256(data).hexdigest() == digest,
        "Untrusted checkpoint",
    )
    record = json.loads(data)
    check(isinstance(record, dict))
    return dict(record)


def fit(
    corpus: Corpus,
    cfg: Config,
    root: Path,
    run_id: str,
    *,
    resume: tuple[Path, str] | None = None,
    stop_after: int | None = None,
) -> tuple[list[Array], Report]:
    k = len(corpus.labels)
    check(2 <= k <= 32 and len(set(corpus.labels)) == k)
    check(corpus.modality in ("vision", "audio"))
    check(set(corpus.partitions) == {"train", "validation", "calibration", "test"})
    fingerprints = {}
    for part, (x, y) in corpus.partitions.items():
        check(
            x.shape == (len(y), cfg.side**2)
            and y.ndim == 1
            and y.dtype.kind in "iu"
            and set(y.tolist()) == set(range(k))
            and bool(np.all((x >= 0) & (x <= 1))),
            "Invalid grid, label or absent class",
        )
        fingerprints[part] = hashlib.sha256(x.tobytes() + y.tobytes()).hexdigest()
    spec = dict(
        config=asdict(cfg),
        modality=corpus.modality,
        labels=list(corpus.labels),
        dataset=corpus.provenance,
        partitions=fingerprints,
        architecture="dense32-16-relu-v1",
    )
    root.mkdir(parents=True, exist_ok=False)
    meta: Report = dict(
        **spec,
        run_id=identifier(run_id),
        started=now(),
        python=platform.python_version(),
        numpy=np.__version__,
        platform=platform.platform(),
        sizes={k: len(v[1]) for k, v in corpus.partitions.items()},
    )
    save(root / "run.json", meta)
    rng = np.random.default_rng(cfg.seed)
    dims = shapes(cfg.side, k)
    weights = [
        rng.normal(0, math.sqrt(2 / s[0]), s) if len(s) == 2 else np.zeros(s)
        for s in dims
    ]
    velocity = [np.zeros_like(w) for w in weights]
    best = [w.copy() for w in weights]
    best_loss = math.inf
    best_epoch = 0
    start = 0
    history: list[Report] = []
    if resume:
        state = read(*resume)
        check(state["spec"] == spec, "Resume configuration or data changed")
        weights, velocity, best = (
            [np.asarray(a, dtype=float) for a in state[name]]
            for name in ("weights", "velocity", "best")
        )
        for values in (weights, velocity, best):
            check(
                [w.shape for w in values] == dims
                and all(np.isfinite(w).all() for w in values)
            )
        best_loss, best_epoch, start, history = (
            state["best_loss"],
            state["best_epoch"],
            state["epoch"],
            state["history"],
        )
    finish = cfg.epochs if stop_after is None else integer(stop_after, 1, cfg.epochs)
    check(start < finish and start - best_epoch < cfg.patience)
    train, y = corpus.partitions["train"]
    val, vy = corpus.partitions["validation"]
    for epoch in range(start + 1, finish + 1):
        rng = np.random.default_rng(cfg.seed + epoch)
        order = rng.permutation(len(train))
        lr = cfg.lr * (
            0.55 + 0.45 * math.cos(math.pi * (epoch - 1) / cfg.epochs)
            if cfg.scheduler == "cosine"
            else 1
        )
        for pos in range(0, len(order), cfg.batch_size):
            idx = order[pos : pos + cfg.batch_size]
            x = train[idx]
            if cfg.augmentation:
                x = np.clip(
                    x + rng.uniform(-cfg.augmentation, cfg.augmentation, (len(x), 1)),
                    0,
                    1,
                )
            a, b, z = forward(x, weights)
            dz = softmax(z)
            dz[np.arange(len(idx)), y[idx]] -= 1
            dz /= len(idx)
            db = (dz @ weights[4].T) * (b > 0)
            da = (db @ weights[2].T) * (a > 0)
            grads = [x.T @ da, da.sum(0), a.T @ db, db.sum(0), b.T @ dz, dz.sum(0)]
            for i, g in enumerate(grads):
                velocity[i] = (
                    (0.85 if cfg.optimizer == "momentum" else 0) * velocity[i]
                    + g
                    + cfg.weight_decay * weights[i]
                )
                weights[i] -= lr * velocity[i]
        p = softmax(forward(train, weights)[2])
        vp = softmax(forward(val, weights)[2])
        score = loss(vp, vy)
        check(math.isfinite(score), "Nonfinite loss")
        history.append(
            dict(
                epoch=epoch,
                lr=lr,
                train_loss=loss(p, y),
                validation_loss=score,
                train_accuracy=float((p.argmax(1) == y).mean()),
                validation_accuracy=float((vp.argmax(1) == vy).mean()),
            )
        )
        if score < best_loss:
            best_loss = score
            best_epoch = epoch
            best = [w.copy() for w in weights]
        if epoch % 5 == 0 or epoch == finish or epoch - best_epoch >= cfg.patience:
            state = dict(
                spec=spec,
                epoch=epoch,
                history=history,
                best_loss=best_loss,
                best_epoch=best_epoch,
                weights=[w.tolist() for w in weights],
                velocity=[w.tolist() for w in velocity],
                best=[w.tolist() for w in best],
            )
            name = f"epoch-{epoch}.json"
            digest = save(root / name, state)
            save(root / (name + ".pin"), dict(sha256=digest))
        if epoch - best_epoch >= cfg.patience:
            break
    best_pin = save(
        root / "best.json", dict(spec=spec, weights=[w.tolist() for w in best])
    )
    meta.update(
        completed=now(),
        history=history,
        best_epoch=best_epoch,
        best_sha256=best_pin,
        validation=metrics(softmax(forward(val, best)[2]), vy, corpus.labels),
    )
    save(root / "history.json", meta)
    return best, meta

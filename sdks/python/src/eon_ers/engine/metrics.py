import numpy as np
from numpy.typing import NDArray

from ..media.common import Report
from .data import Array


def softmax(z: Array) -> Array:
    exp = np.exp(z - z.max(axis=1, keepdims=True))
    return np.asarray(exp / exp.sum(axis=1, keepdims=True), dtype=float)


def loss(p: Array, y: NDArray[np.int64]) -> float:
    return float(-np.log(np.maximum(1e-15, p[np.arange(len(y)), y])).mean())


def metrics(p: Array, y: NDArray[np.int64], labels: tuple[str, ...]) -> Report:
    pred = p.argmax(axis=1)
    c = np.zeros((len(labels), len(labels)), dtype=int)
    np.add.at(c, (y, pred), 1)
    counts = c.sum(1)
    recall = c.diagonal() / np.maximum(counts, 1)
    precision = c.diagonal() / np.maximum(c.sum(0), 1)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-15)
    bins = []
    ece = 0.0
    score = p.max(1)
    for i in range(10):
        selected = np.minimum((score * 10).astype(int), 9) == i
        if not selected.any():
            continue
        conf = float(score[selected].mean())
        acc = float((pred[selected] == y[selected]).mean())
        bins.append(
            dict(bin=i, count=int(selected.sum()), confidence=conf, accuracy=acc)
        )
        ece += abs(conf - acc) * float(selected.mean())
    return dict(
        accuracy=float((pred == y).mean()),
        balanced_accuracy=float(recall.mean()),
        macro_f1=float(f1.mean()),
        weighted_f1=float(f1 @ counts / len(y)),
        loss=loss(p, y),
        confusion=c.tolist(),
        classes={
            name: dict(
                precision=float(precision[i]),
                recall=float(recall[i]),
                f1=float(f1[i]),
                support=int(counts[i]),
                fp=int(c[:, i].sum() - c[i, i]),
                fn=int(counts[i] - c[i, i]),
            )
            for i, name in enumerate(labels)
        },
        ece=ece,
        brier=float(np.square(p - np.eye(len(labels))[y]).sum(1).mean()),
        reliability=bins,
    )

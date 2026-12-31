"""Version-pinned materialization from the private Phase 2 registry."""

import json
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files
from typing import Any, Callable, Mapping

import numpy as np
from numpy.typing import NDArray

from ..media.common import Context, Report, Source, check, identifier, load
from ..media.dataset import Registry, audit, split
from ..media.validation import canonical

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Corpus:
    modality: str
    labels: tuple[str, ...]
    provenance: Report
    partitions: dict[str, tuple[Array, NDArray[np.int64]]]


def taxonomy(modality: str) -> tuple[str, ...]:
    items = json.loads(
        files(__package__).joinpath("taxonomy.json").read_text(encoding="utf-8")
    )
    return tuple(
        x["id"] for x in items if x["modality"] == modality and x["role"] == "class"
    )


def materialize(
    registry: Registry,
    dataset_id: str,
    version: str,
    sources: Mapping[str, Source],
    modality: str,
    features: Callable[[bytes], Array],
    *,
    rights_review: str,
    labels: tuple[str, ...] | None = None,
    calibration_groups: frozenset[str] = frozenset(),
) -> Corpus:
    """Require a reviewed training-use record. No redistribution or production grant."""
    snap = registry.get(dataset_id, version)
    doc = snap["manifest"]
    record = snap["provenance"]
    synthetic = record["consent_status"] == "synthetic"
    check(
        (synthetic or record["consent_status"] == "authorized")
        and snap["participant_independent"] is True,
        "Authorized participant-independent snapshot required",
    )
    check(
        doc["version"] == version
        and doc["dataset_id"] == dataset_id
        and modality in ("vision", "audio")
    )
    check(split(doc, snap["seed"]) == snap["splits"], "Partition mismatch")
    report = audit(doc, sources, snap["annotations"], snap["splits"])
    check(report["valid"] and report == snap["validation"], "Snapshot audit failed")
    classes = labels or taxonomy(modality)
    check(
        len(set(classes)) == len(classes)
        and 2 <= len(classes) <= 32
        and all(
            x.startswith("icon_" if modality == "vision" else "tone_")
            if synthetic
            else x in taxonomy(modality)
            for x in classes
        )
    )
    active: dict[tuple[str, str], Report] = {}
    for row in snap["annotations"]:
        if row["dimension"] == (
            "expression" if modality == "vision" else "vocal_delivery"
        ):
            active[row["sample_id"], row["annotator_id"]] = row
    votes: dict[str, set[str]] = defaultdict(set)
    for (key, _), row in active.items():
        if (
            (
                row["method"] == "machine"
                if synthetic
                else row["method"] in ("human", "expert", "adjudicated")
            )
            and row["quality"] == "accepted"
            and row["label"]
        ):
            votes[key].add(row["label"])
    sets: dict[str, list[Any]] = defaultdict(list)
    owners: dict[tuple[str, str], str] = {}
    for row in doc["samples"]:
        if row["modality"] != ("image" if modality == "vision" else "audio"):
            continue
        key = row["sample_id"]
        part = snap["splits"][key]
        if row["group_id"] in calibration_groups:
            check(part == "validation", "Reserve calibration only from validation")
            part = "calibration"
        for field in ("participant_id", "source_ref", "group_id", "sha256"):
            check(
                owners.setdefault((field, row[field]), part) == part,
                "Partition leakage",
            )
        check(
            len(votes[key]) == 1 and votes[key] <= set(classes),
            "Missing, conflicting or unsupported label",
        )
        payload = load(sources[row["source_ref"]], Context())
        check(sha256(payload).hexdigest() == row["sha256"])
        sets[part].append((features(payload), classes.index(next(iter(votes[key])))))
    meta = dict(
        dataset_id=dataset_id,
        version=version,
        manifest_sha256=sha256(canonical(snap).encode()).hexdigest(),
        license_ref=record["license_ref"],
        rights_review=identifier(rights_review),
        scope="synthetic" if synthetic else "research",
    )
    return Corpus(
        modality,
        classes,
        meta,
        {
            k: (
                np.stack([v[0] for v in pairs]),
                np.array([v[1] for v in pairs], dtype=np.int64),
            )
            for k, pairs in sets.items()
        },
    )

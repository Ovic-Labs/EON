"""Private dataset registry. Raw bytes and path resolvers remain caller-owned."""

import hashlib
import json
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Self

from .. import SCHEMA_VERSION, __version__
from ..errors import ERSError, InvalidInputError
from .common import Context, Report, Source, check, identifier, integer, load
from .validation import canonical, validate


def sample(
    dataset_id: str,
    sample_id: str,
    modality: str,
    source_ref: str,
    source: Source,
    *,
    group_id: str,
    participant_id: str | None,
    license_ref: str,
    consent_ref: str,
    annotation_refs: tuple[str, ...] = (),
) -> Report:
    data = load(source, Context())
    if modality == "image":
        from .vision import process

        info = process(data).report
    elif modality == "audio":
        from .audio import process as audio

        info = audio(data).report
    elif modality == "video":
        from .video import Stream

        with Stream(data, stride=100) as stream:
            for _ in stream:
                pass
            info = stream.report
            check(info["status"] == "processed", "Incomplete video validation")
    else:
        raise InvalidInputError("Unsupported dataset modality")
    row = dict(
        sample_id=sample_id,
        dataset_id=dataset_id,
        modality=modality,
        source_ref=source_ref,
        group_id=group_id,
        participant_id=participant_id,
        file_format=info["source_format"],
        file_size=len(data),
        width=info.get("width"),
        height=info.get("height"),
        duration_us=info.get("duration_us"),
        annotation_refs=sorted(annotation_refs),
        license_ref=license_ref,
        consent_ref=consent_ref,
        status="processed",
        sha256=hashlib.sha256(data).hexdigest(),
    )
    manifest(dataset_id, "check", [row])
    return row


def manifest(dataset_id: str, version: str, samples: list[Report]) -> Report:
    result = dict(
        schema_version=SCHEMA_VERSION,
        dataset_id=dataset_id,
        version=version,
        sample_count=len(samples),
        samples=samples,
    )
    validate("manifest", result)
    check(
        len({row["sample_id"] for row in samples}) == len(samples),
        "Duplicate sample ID",
    )
    check(
        all(
            row["dataset_id"] == dataset_id
            and len(set(row["annotation_refs"])) == len(row["annotation_refs"])
            for row in samples
        )
    )
    result["samples"] = sorted(samples, key=lambda row: row["sample_id"])
    return result


def rows(doc: Report) -> list[Report]:
    validate("manifest", doc)
    ordered = manifest(doc["dataset_id"], doc["version"], doc["samples"])
    check(doc["sample_count"] == ordered["sample_count"], "Incorrect sample count")
    return list(ordered["samples"])


def split(
    doc: Report,
    seed: int = 0,
    participant_independent: bool = True,
    percent: tuple[int, int, int] = (70, 15, 15),
) -> dict[str, str]:
    """Union all connected sources, duplicate contents and participant groups."""
    integer(seed)
    check(type(participant_independent) is bool)
    check(
        len(percent) == 3
        and sum(percent) == 100
        and all(type(n) is int and n > 0 for n in percent)
    )
    items = rows(doc)
    parents = {r["sample_id"]: r["sample_id"] for r in items}

    def root(key: str) -> str:
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    groups: dict[tuple[str, str], str] = {}
    fields = ["source_ref", "group_id", "sha256"]
    if participant_independent:
        fields.append("participant_id")
    for row in items:
        for field in fields:
            check(
                row[field] is not None, "Participant ID required for independent splits"
            )
            a = root(row["sample_id"])
            b = root(groups.setdefault((field, row[field]), a))
            parents[max(a, b)] = min(a, b)
    result = {}
    for key in parents:
        bucket = (
            int(hashlib.sha256(f"{seed}:{root(key)}".encode()).hexdigest(), 16) % 100
        )
        result[key] = (
            "train"
            if bucket < percent[0]
            else "validation"
            if bucket < sum(percent[:2])
            else "test"
        )
    return result


def audit(
    doc: Report,
    sources: Mapping[str, Source],
    annotations: list[Report],
    splits: Mapping[str, str],
) -> Report:
    from .annotations import review

    items = rows(doc)
    check(
        set(splits) == {r["sample_id"] for r in items}
        and set(splits.values()) <= {"train", "validation", "test"}
    )
    seen: set[str] = set()
    group_splits: dict[tuple[str, str], str] = {}
    issues: Counter[str] = Counter()
    for row in items:
        key = row["sample_id"]
        for field in ("source_ref", "group_id", "participant_id", "sha256"):
            value = row[field]
            if (
                value
                and group_splits.setdefault((field, value), splits[key]) != splits[key]
            ):
                issues["leakage"] += 1
        if row["sha256"] in seen:
            issues["duplicate"] += 1
        seen.add(row["sha256"])
        source = sources.get(row["source_ref"])
        if source is None:
            issues["missing"] += 1
            continue
        try:
            data = load(source, Context())
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                issues["checksum"] += 1
            observed = sample(
                doc["dataset_id"],
                key,
                row["modality"],
                row["source_ref"],
                data,
                group_id=row["group_id"],
                participant_id=row["participant_id"],
                license_ref=row["license_ref"],
                consent_ref=row["consent_ref"],
                annotation_refs=tuple(row["annotation_refs"]),
            )
            if observed != row:
                issues["invalid_metadata"] += 1
        except ERSError as exc:
            issues[
                "missing"
                if str(exc) == "Missing media file"
                else "unsupported"
                if exc.code == "ERS_006"
                else "invalid"
            ] += 1
    stats = review(annotations, items)
    return dict(
        dataset_id=doc["dataset_id"],
        version=doc["version"],
        total=len(items),
        modalities=dict(Counter(r["modality"] for r in items)),
        formats=dict(Counter(r["file_format"] for r in items)),
        splits=dict(Counter(splits.values())),
        annotations=stats,
        issues=dict(issues),
        valid=not issues,
        quality=dict(
            verified=len(items)
            - sum(
                issues[k]
                for k in ("missing", "invalid", "unsupported", "invalid_metadata")
            )
        ),
    )


class Registry:
    def __init__(self, path: Path) -> None:
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS datasets (id TEXT PRIMARY KEY, record TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS versions (dataset TEXT, version TEXT, record TEXT NOT NULL, PRIMARY KEY(dataset,version));
        CREATE TRIGGER IF NOT EXISTS immutable BEFORE UPDATE ON versions BEGIN SELECT RAISE(ABORT,'immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON versions BEGIN SELECT RAISE(ABORT,'immutable'); END;
        """)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: Any) -> None:
        self.db.close()

    def register(self, record: Report) -> None:
        validate("registry", record)
        check(
            datetime.fromisoformat(record["updated_at"])
            >= datetime.fromisoformat(record["created_at"])
        )
        try:
            with self.db:
                self.db.execute(
                    "INSERT INTO datasets VALUES (?,?)",
                    (record["dataset_id"], canonical(record)),
                )
        except sqlite3.IntegrityError:
            raise InvalidInputError("Duplicate dataset") from None

    def get(self, dataset_id: str, version: str | None = None) -> Report:
        row = (
            self.db.execute(
                "SELECT record FROM datasets WHERE id=?", (dataset_id,)
            ).fetchone()
            if version is None
            else self.db.execute(
                "SELECT record FROM versions WHERE dataset=? AND version=?",
                (dataset_id, version),
            ).fetchone()
        )
        check(row is not None, "Unknown registry key")
        return dict(json.loads(row[0]))

    def publish(
        self,
        doc: Report,
        sources: Mapping[str, Source],
        annotations: list[Report],
        *,
        annotation_version: str,
        config: Report,
        seed: int = 0,
        participant_independent: bool = True,
        governance: Report | None = None,
    ) -> Report:
        if governance is not None:
            check(
                type(governance) is dict
                and set(governance)
                == {
                    "purpose",
                    "jurisdiction",
                    "retention",
                    "withdrawal",
                    "annotation_source",
                }
                and all(
                    type(v) is str and v.strip() and len(v) <= 256
                    for v in governance.values()
                ),
                "Incomplete governance record",
            )
        items = rows(doc)
        record = self.get(doc["dataset_id"])
        check(
            record["consent_status"] in ("authorized", "synthetic"),
            "Consent review required",
        )
        check(
            all(r["license_ref"] == record["license_ref"] for r in items),
            "License mismatch",
        )
        doc = manifest(doc["dataset_id"], doc["version"], items)
        parts = split(doc, seed, participant_independent)
        report = audit(doc, sources, annotations, parts)
        check(report["valid"], "Resolve validation findings before publishing")
        snapshot = dict(
            manifest=doc,
            provenance=record,
            processing_version=__version__,
            config=config,
            annotation_version=identifier(annotation_version),
            annotations=annotations,
            validation=report,
            splits=parts,
            seed=seed,
            participant_independent=participant_independent,
        )
        if governance is not None:
            snapshot["governance"] = governance.copy()
        try:
            with self.db:
                self.db.execute(
                    "INSERT INTO versions VALUES (?,?,?)",
                    (doc["dataset_id"], doc["version"], canonical(snapshot)),
                )
        except sqlite3.IntegrityError:
            raise InvalidInputError("Immutable version already exists") from None
        return snapshot

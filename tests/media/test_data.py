import copy

import pytest
from eon_ers.errors import InvalidInputError
from eon_ers.media.annotations import review
from eon_ers.media.dataset import Registry, audit, manifest, sample, split

from .fixtures import movie, picture, waveform

DATE = "2026-01-01T00:00:00Z"
RECORD = dict(
    schema_version="1.0.0",
    dataset_id="d",
    name="Signals",
    description="generated",
    source="fixture",
    license_ref="local",
    consent_status="synthetic",
    method="procedural",
    version="v1",
    created_at=DATE,
    updated_at=DATE,
)


def make(k=1, group="g", participant="p", refs=(), kind="image", data=None):
    return sample(
        "d",
        f"s{k}",
        kind,
        f"r{k}",
        data or picture(),
        group_id=group,
        participant_id=participant,
        license_ref="local",
        consent_ref="fixture",
        annotation_refs=refs,
    )


def note(aid, annotator, label="unknown", method="human", **changes):
    row = dict(
        schema_version="1.0.0",
        annotation_id=aid,
        sample_id="s1",
        annotator_id=annotator,
        annotated_at=DATE,
        dimension="expression",
        label=label,
        confidence=0.5,
        method=method,
        context="test",
        quality="accepted",
        revision=1,
        previous=None,
        evidence=[],
    )
    return {**row, **changes}


def test_registry(tmp_path):
    sources = {"r1": picture(), "r2": waveform(), "r3": movie()}
    rows = [
        make(refs=("a",)),
        make(2, kind="audio", data=sources["r2"]),
        make(3, kind="video", data=sources["r3"]),
    ]
    doc = manifest("d", "v1", rows)
    assert doc == manifest("d", "v1", list(reversed(rows)))
    args = (doc, sources, [note("a", "actor")])
    db = tmp_path / "private.db"
    with Registry(db) as registry:
        registry.register(RECORD)
        with pytest.raises(InvalidInputError):
            registry.register(RECORD)
        policy = dict(
            purpose="engineering",
            jurisdiction="local",
            retention="test only",
            withdrawal="synthetic",
            annotation_source="generator",
        )
        with pytest.raises(InvalidInputError):
            registry.publish(*args, config={}, annotation_version="v1", governance={})
        published = registry.publish(
            *args, config={"color": "RGB"}, annotation_version="v1", governance=policy
        )
        assert published["governance"] == policy
        with pytest.raises(InvalidInputError):
            registry.publish(*args, config={}, annotation_version="v1")
        assert published["validation"]["modalities"] == {
            "audio": 1,
            "image": 1,
            "video": 1,
        }
    with Registry(db) as registry:
        assert registry.get("d", "v1") == published
    assert "actor" not in str(published["validation"])
    assert published["validation"] == audit(*args, published["splits"])


def test_denied(tmp_path):
    with Registry(tmp_path / "db") as registry:
        registry.register({**RECORD, "consent_status": "pending"})
        with pytest.raises(InvalidInputError):
            registry.publish(
                manifest("d", "v1", [make()]),
                {"r1": picture()},
                [],
                annotation_version="v1",
                config={},
            )


def test_invalid():
    row = make()
    with pytest.raises(InvalidInputError):
        manifest("d", "v1", [row, row])
    doc = manifest("d", "v1", [row, make(2)])
    report = audit(doc, {"r1": b"unsupported"}, [], split(doc))
    assert report["issues"] == dict(missing=1, checksum=1, duplicate=1, unsupported=1)
    report = audit(
        doc, {"r1": picture(color="blue"), "r2": picture()[:30]}, [], split(doc)
    )
    assert (
        report["issues"]["invalid"] == 1 and report["issues"]["invalid_metadata"] == 1
    )
    doc["sample_count"] = 5
    with pytest.raises(InvalidInputError):
        split(doc)


def test_independence():
    items = [
        make(i, f"g{i}", f"p{i}", data=picture(color=(i, 10, 10))) for i in range(50)
    ]
    items[1]["group_id"] = items[0]["group_id"]
    items[2]["participant_id"] = items[1]["participant_id"]
    doc = manifest("d", "v1", items)
    result = split(doc, 42)
    assert result == split(copy.deepcopy(doc), 42)
    assert set(result.values()) == {"train", "validation", "test"}
    assert result["s0"] == result["s1"] == result["s2"]
    assert result != split(doc, 43)
    forced = {**result, "s0": "test", "s1": "train"}
    assert audit(doc, {}, [], forced)["issues"]["leakage"] > 0
    items[0]["participant_id"] = None
    with pytest.raises(InvalidInputError):
        split(doc)
    assert split(doc, participant_independent=False)


def test_review():
    records = [
        note("a", "one"),
        note("b", "two", "ambiguous", "expert"),
        note("m", "model", method="machine"),
        note("d", "editor", method="adjudicated", evidence=["a", "b"]),
    ]
    items = [make(refs=("a", "b", "m", "d"))]
    stats = review(records, items)
    assert (
        stats["agreement"] == 0
        and stats["pairs"] == stats["disagreements"] == stats["adjudications"] == 1
    )
    records.append(note("r", "one", method="corrected", previous="a", revision=2))
    items[0]["annotation_refs"].append("r")
    assert review(records, items)["agreement"] is None
    records[-1]["previous"] = "b"
    with pytest.raises(InvalidInputError):
        review(records, items)


@pytest.mark.parametrize(
    "change",
    [
        dict(confidence=1.5),
        dict(method="truth"),
        dict(annotated_at="today"),
        dict(revision=3),
        dict(sample_id="unlinked"),
    ],
)
def test_annotation_reject(change):
    with pytest.raises(InvalidInputError):
        review([note("a", "one", **change)], [make(refs=("a",))])

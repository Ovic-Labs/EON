"""Append-only annotation history and descriptive pair agreement."""

from collections import Counter, defaultdict
from datetime import datetime

from .common import Report, check
from .validation import validate


def review(records: list[Report], samples: list[Report]) -> Report:
    expected = {r["sample_id"]: set(r["annotation_refs"]) for r in samples}
    seen: dict[str, Report] = {}
    active: dict[tuple[str, str, str], Report] = {}
    decisions = 0
    for row in records:
        validate("annotation", row)
        sid, aid = row["sample_id"], row["annotation_id"]
        check(
            aid not in seen and sid in expected and aid in expected[sid],
            "Unlinked or duplicate annotation",
        )
        expected[sid].remove(aid)
        key = (sid, row["dimension"], row["annotator_id"])
        previous = active.get(key)
        if previous is None:
            check(
                row["revision"] == 1
                and row["previous"] is None
                and row["method"] != "corrected"
            )
        else:
            check(
                row["previous"] == previous["annotation_id"]
                and row["revision"] == previous["revision"] + 1,
                "Revision conflict",
            )
            check(
                datetime.fromisoformat(row["annotated_at"])
                >= datetime.fromisoformat(previous["annotated_at"])
            )
            check(
                row["method"] in ("corrected", "adjudicated"), "Use a revision method"
            )
        if row["method"] == "adjudicated":
            check(len(set(row["evidence"])) >= 2 and row["label"] is not None)
            decisions += 1
        for ref in row["evidence"]:
            check(
                ref in seen
                and seen[ref]["sample_id"] == sid
                and seen[ref]["dimension"] == row["dimension"]
            )
        active[key] = seen[aid] = row
    check(not any(expected.values()), "Annotation reference missing")
    labels: Counter[str] = Counter()
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    labeled = set()
    for (sample, dimension, _), row in active.items():
        if row["quality"] != "accepted" or row["label"] is None:
            continue
        labels[f"{dimension}/{row['method']}/{row['label']}"] += 1
        labeled.add(sample)
        if row["method"] in ("human", "expert") and not row["evidence"]:
            groups[sample, dimension].append(row["label"])
    pairs = matches = 0
    for values in groups.values():
        pairs += len(values) * (len(values) - 1) // 2
        matches += sum(n * (n - 1) // 2 for n in Counter(values).values())
    return dict(
        distribution=dict(labels),
        agreement=matches / pairs if pairs else None,
        disagreements=pairs - matches,
        pairs=pairs,
        adjudications=decisions,
        missing_samples=len(samples) - len(labeled),
        missing_labels=sum(r["label"] is None for r in active.values()),
    )

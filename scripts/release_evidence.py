"""Collect local qualification evidence from the candidate's actual test reports."""

import json
from pathlib import Path
from xml.etree import ElementTree

from bundle import root, sha, version, write

summary = {}
for name in ("p7311", "p7312", "p7cpp", "p7consumer", "p7release"):
    suite = ElementTree.parse(Path("build") / (name + ".xml"))
    count = len(list(suite.iter("testcase")))
    if not count or any(
        list(suite.iter(tag)) for tag in ("failure", "error", "skipped")
    ):
        raise ValueError(name)
    summary[name] = dict(passed=count, failed=0, skipped=0)
for major in ("22", "24"):
    lines = (
        Path("build/p7node" + major + ".txt").read_text(encoding="utf8").splitlines()
    )
    if not all(
        any(line.endswith(metric) for line in lines)
        for metric in ("pass 8", "fail 0", "skipped 0")
    ):
        raise ValueError(major)
    summary["node" + major] = dict(passed=8, failed=0, skipped=0)
repeat = {}
for p in [
    *sorted((root / "python").glob("*")),
    *sorted((root / "typescript").glob("*")),
]:
    other = Path("build/p7repeat") / (
        "normalized.tar.gz" if p.suffix == ".gz" else p.name
    )
    if sha(p) != sha(other):
        raise ValueError(p.name)
    repeat[p.name] = sha(other)
wheel = f"eon_ers_python-{version}-py3-none-any.whl"
if sha(Path("build/p7rebuilt") / wheel) != repeat[wheel]:
    raise ValueError("Wheel rebuilt from sdist differs")
report = dict(
    suites=summary,
    passed=sum(x["passed"] for x in summary.values()),
    repeat=repeat,
    sdist_to_wheel_identical=True,
)
write(root / "verification/tests.json", report)
print(json.dumps(report))

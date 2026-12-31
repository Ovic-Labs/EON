"""Collect local candidate evidence without test logs or host identifiers."""

import hashlib
import json
import tarfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree


def digest(data):
    return hashlib.sha256(data).hexdigest()


root = Path("build")


def write(name, data):
    (root / name).write_text(json.dumps(data, indent=2) + "\n")


tests = {}
for run in ("p6311", "p6312", "clean312", "p6cpp/cpp", "p6consumer/consumer"):
    suite = ElementTree.parse("build/" + run + ".xml")
    results = [(t.get("classname", ""), t.get("name")) for t in suite.iter("testcase")]
    assert not any(list(suite.iter(tag)) for tag in ("failure", "error", "skipped"))
    assert (
        len(results)
        == {
            "p6311": 210,
            "p6312": 210,
            "clean312": 210,
            "p6cpp/cpp": 13,
            "p6consumer/consumer": 1,
        }[run]
    )
    tests[run] = dict(passed=len(results), cases=results)
for n in ("22", "24"):
    lines = Path(f"build/p6node{n}.txt").read_text(encoding="utf8").splitlines()
    assert any("pass 8" in line for line in lines)
    tests["node" + n] = dict(passed=8, summary=lines[-8:])
write("tests.json", tests)
data = {}
for p in sorted(Path("build/p6dist").iterdir()):
    other = Path("build/p6repeat") / p.name
    hashes = [digest(x.read_bytes()) for x in (p, other)]
    record = dict(sha256=hashes[0], rebuilt=hashes[1], identical=hashes[0] == hashes[1])
    if p.name.endswith(".tar.gz"):

        def members(path):
            with tarfile.open(path) as archive:
                return {
                    m.name: digest(archive.extractfile(m).read())
                    for m in archive
                    if m.isfile()
                }

        record["same_file_contents"] = members(p) == members(other)
    else:
        assert record["identical"]
    data[p.name] = record
installed = Path("build/p6install")
with zipfile.ZipFile("build/p6cpp-0.6.0.zip", "w") as archive:
    for file in sorted(installed.rglob("*")):
        if file.is_file():
            archive.writestr(
                zipfile.ZipInfo(file.relative_to(installed).as_posix()),
                file.read_bytes(),
            )
data["p6cpp-0.6.0.zip"] = dict(
    sha256=digest(Path("build/p6cpp-0.6.0.zip").read_bytes())
)
write("artifacts.json", data)

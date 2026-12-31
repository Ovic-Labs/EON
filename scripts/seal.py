"""Generate or independently verify a detached, hash-pinned local release manifest."""

import argparse
import json
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path

from bundle import root, sha, version, write

manifest = root / "release-manifest.json"
checks = root / "checksums/SHA256SUMS.txt"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(name):
    return json.loads((root / name).read_text(encoding="utf8"))


def assets():
    require(
        not root.is_symlink()
        and not (getattr(root.lstat(), "st_file_attributes", 0) & 1024),
        "Invalid release root",
    )
    files = {}
    for p in sorted(root.rglob("*")):
        require(
            not p.is_symlink()
            and not (getattr(p.lstat(), "st_file_attributes", 0) & 1024),
            "Link in release",
        )
        if p in (manifest, checks) or p.is_dir():
            continue
        name = p.relative_to(root).as_posix()
        require(
            p.is_file()
            and re.fullmatch(r"[A-Za-z0-9_./+-]+", name)
            and p.suffix in (".whl", ".gz", ".tgz", ".zip", ".json", ".txt", ".md"),
            name,
        )
        files[name] = dict(bytes=p.stat().st_size, sha256=sha(p))
    return files


def sums(files):
    return "".join(
        f"{entry['sha256']}  {key}\n" for key, entry in sorted(files.items())
    ).encode()


def verify(pin):
    require(sha(manifest) == pin, "Manifest digest mismatch")
    report = read("release-manifest.json")
    require(
        report["version"] == version and report["channel"] == "internal",
        "Release identity mismatch",
    )
    files = assets()
    require(
        files == report["files"] and checks.read_bytes() == sums(files),
        "Release contents changed",
    )
    return len(files)


def seal(source):
    assets()
    pins = {
        line.split("--hash=sha256:")[1]
        for line in Path("deployment/offline311.txt").read_text().splitlines()
    }
    wheels = list((root / "offline").glob("*.whl"))
    require(
        len(wheels) == len(pins) and {sha(p) for p in wheels} == pins,
        "Unexpected offline wheel set",
    )
    for name in (
        f"cpp/EonERS-{version}-windows-x64.zip",
        f"cpp/EonERS-{version}-source.zip",
        f"python/eon_ers_python-{version}.tar.gz",
        "notes/RELEASE_NOTES.md",
    ):
        require((root / name).is_file(), name)
    for name in (root / "cpp").glob("*.zip"):
        with zipfile.ZipFile(name) as z:
            require(
                z.testzip() is None
                and all(
                    not n.endswith(".eon") and ".." not in Path(n).parts
                    for n in z.namelist()
                ),
                "Invalid native archive",
            )
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", source + "^{commit}"], text=True
    ).strip()
    subprocess.run(
        [
            "git",
            "diff",
            "--exit-code",
            commit,
            "--",
            "sdks",
            "VERSION",
            "CMakeLists.txt",
            "pyproject.toml",
            "package*.json",
            "tests/models/registry",
            "examples/release",
            "deployment/profiles",
        ],
        check=True,
    )
    for name in ("install_python", "native", "node"):
        runs = read("verification/" + name + ".json")["runs"]
        require(runs and all(r["actual"] == r["expected"] for r in runs), name)
    for id in ("311", "312"):
        require(read("sbom/python" + id + ".json")["components"], "Empty BOM")
        deps = read("verification/audit" + id + ".json")["dependencies"]
        require(deps and all(d.get("vulns") == [] for d in deps), "Audit failed")
    require(
        read("verification/npm.json")["metadata"]["vulnerabilities"]["total"] == 0,
        "npm audit failed",
    )
    models = read("models/index.json")["models"]
    require(
        len(models) == 2
        and all(m["compatible"] and not m["release_approved"] for m in models),
        "Unexpected model scope",
    )
    with zipfile.ZipFile(root / f"developer-kit-{version}.zip") as z:
        require(
            {"demo.mjs", "demo.mts", "demo.py", "main.cpp", "GUIDE.md", "LICENSE"}
            <= set(z.namelist())
            and z.testzip() is None,
            "Invalid kit",
        )
    with tarfile.open(root / f"typescript/ovic-labs-eon-ers-{version}.tgz") as t:
        pkg = json.load(t.extractfile("package/package.json"))
        require(
            pkg["name"] == "@ovic-labs/eon-ers"
            and pkg["type"] == "module"
            and "package/README.md" in t.getnames(),
            "Wrong Node artifact",
        )
    with zipfile.ZipFile(
        root / f"python/eon_ers_python-{version}-py3-none-any.whl"
    ) as z:
        metadata = z.read(next(n for n in z.namelist() if n.endswith("/METADATA")))
        require(
            b"Name: eon-ers-python" in metadata and b"OVIC EON ERS Python" in metadata,
            "Wheel identity or README missing",
        )
    stamp = Path("build/p7timestamp.txt").read_text().strip()
    for p in root.rglob("*"):
        if p.suffix in (".json", ".md", ".txt") and p.is_file():
            p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n"))
    files = assets()
    checks.parent.mkdir(exist_ok=True)
    checks.write_bytes(sums(files))
    write(
        manifest,
        dict(
            product="OVIC EON ERS",
            version=version,
            channel="internal",
            published=False,
            build_utc=stamp,
            release_date=None,
            source=commit,
            build_id=f"internal-{version}-{commit[:12]}",
            platform="Windows x64 CPU",
            python=["3.11", "3.12"],
            node=["22", "24"],
            cpp="C++20 LLVM-MinGW Clang 23.1.8 / CMake 4.5.1 / bcrypt",
            models="EON3 0.1.0 synthetic only, external local registry",
            schema="1.0.0",
            decision_schema="1.0",
            profile_schema="1.0.0",
            license="All rights reserved. No redistribution approval.",
            limitations=[
                "No authorized human model",
                "No robot qualification",
                "No public release",
                "Unsigned",
            ],
            files=files,
        ),
    )
    print("Manifest SHA-256", sha(manifest))
    verify(sha(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source")
    group.add_argument("--verify")
    a = parser.parse_args()
    if a.source:
        seal(a.source)
    else:
        print("Verified assets", verify(a.verify))

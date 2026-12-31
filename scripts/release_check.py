"""Offline release gate. Inspect artifacts without unpacking or running archive code."""

import hashlib
import json
import sys
import tarfile
import tomllib
import zipfile
from email import message_from_bytes
from pathlib import Path, PurePosixPath


def require(ok, detail):
    if not ok:
        raise SystemExit(detail)


def fingerprint():
    return {
        p.as_posix(): hashlib.sha256(
            json.dumps(
                json.loads(p.read_text()), sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        for p in sorted(Path("schemas").rglob("*.schema.json"))
    }


lock = Path("interfaces/common/schema-lock.json")
if sys.argv[1:] == ["--record"]:
    lock.write_text(json.dumps(fingerprint(), indent=2) + "\n")
    raise SystemExit
require(
    fingerprint() == json.loads(lock.read_text()),
    "Review schema migration before updating the lock",
)
version = Path("VERSION").read_text().strip()
root = tomllib.loads(Path("pyproject.toml").read_text())
sub = tomllib.loads(Path("sdks/python/pyproject.toml").read_text())
require(
    root["project"] == sub["project"] and root["project"]["version"] == version,
    "Python package drift",
)
require(
    f"VERSION {version} " in Path("CMakeLists.txt").read_text(),
    "Root CMake version mismatch",
)
for folder in ("sdks/javascript", "sdks/python"):
    require(
        Path(folder, "LICENSE").read_text().strip()
        == Path("LICENSE").read_text().strip(),
        "License mismatch",
    )
for pkg, record in json.loads(Path("package-lock.json").read_text())[
    "packages"
].items():
    if pkg.startswith("node_modules/") and not record.get("link"):
        require(
            record.get("integrity") and record.get("license"),
            "Missing license or integrity metadata for " + pkg,
        )
if len(sys.argv) == 1:
    raise SystemExit
folder = Path(sys.argv[1])
artifacts = [
    folder / f"eon_ers_python-{version}-py3-none-any.whl",
    folder / f"eon_ers_python-{version}.tar.gz",
    folder / f"ovic-labs-eon-ers-{version}.tgz",
]
for file in artifacts:
    if file.suffix == ".whl":
        with zipfile.ZipFile(file) as wheel:
            names = wheel.namelist()
            require(wheel.testzip() is None, "Wheel integrity check failed")
            metadata = message_from_bytes(
                wheel.read(next(n for n in names if n.endswith("/METADATA")))
            )
            require(
                metadata["Version"] == version
                and metadata["License-Expression"] == "LicenseRef-OVIC-Proprietary",
                "Wheel metadata mismatch",
            )
    else:
        with tarfile.open(file, "r:gz") as archive:
            names = []
            for item in archive:
                require(item.isfile() or item.isdir(), "Link or special member")
                if item.isfile():
                    names.append(item.name)
            if file.suffix == ".tgz":
                package = json.load(archive.extractfile("package/package.json"))
                require(
                    package["license"] == "UNLICENSED"
                    and package["version"] == version,
                    "npm metadata mismatch",
                )
                require(
                    "package/dist/index.d.ts" in names
                    and "package/dist/index.js" in names,
                    "Missing declarations or code",
                )
    require(
        len(names) == len(set(names)) and any(n.endswith("/LICENSE") for n in names),
        "Duplicate or unlicensed archive",
    )
    if file.suffix != ".tgz":
        require(
            any(n.endswith("/sdk_contracts.json") for n in names), "Missing schemas"
        )
    for n in names:
        path = PurePosixPath(n)
        require(
            not path.is_absolute()
            and not {"..", "tests", "private", "node_modules", ".git"}.intersection(
                path.parts
            )
            and ":" not in n
            and "\\" not in n
            and not path.name.startswith(".")
            and path.suffix
            in (
                ".py",
                ".js",
                ".ts",
                ".typed",
                ".md",
                ".txt",
                ".cfg",
                ".toml",
                ".json",
                "",
            ),
            "Unexpected member " + n,
        )
    print(hashlib.sha256(file.read_bytes()).hexdigest(), file.name)

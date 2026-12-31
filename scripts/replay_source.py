"""Replay audited SDK package bytes from Git, without modifying the working tree."""

import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from bundle import archive, normalize_sdist, sha, tree

report = json.loads(Path("release/release-manifest.json").read_text())
commit = report["source"]
version = report["version"]
recipe = json.loads(Path("deployment/source-inputs.json").read_text())
recipe["sha256"] = {entry["path"]: entry["sha256"] for entry in recipe.pop("files")}
if recipe["source"] != commit:
    raise ValueError("Source recipe mismatch")


def run(*argv):
    subprocess.run(argv, cwd=root, env=env, check=True, timeout=240)


def verify(file, name):
    if sha(file) != report["files"][name]["sha256"]:
        raise ValueError("Rebuild mismatch: " + name)
    print("MATCH", name, flush=True)


env = os.environ.copy()
env["SOURCE_DATE_EPOCH"] = subprocess.check_output(
    ["git", "show", "-s", "--format=%ct", commit], text=True
).strip()
with TemporaryDirectory() as folder:
    root = Path(folder)
    # Restore exact local newline conventions before any compiler sees the source.
    blob = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            commit,
            "sdks",
            "package.json",
            "package-lock.json",
            "LICENSE",
            "NOTICE",
            "examples/release",
        ]
    )
    with ZipFile(BytesIO(blob)) as z:
        for member in z.infolist():
            if member.is_dir():
                continue
            path = root / member.filename
            if not path.resolve().is_relative_to(root):
                raise ValueError("Unexpected archive path")
            path.parent.mkdir(exist_ok=True, parents=True)
            data = z.read(member)
            if member.filename in recipe["crlf"]:
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            elif member.filename in recipe["mixed"]:
                lines = data.splitlines(keepends=True)
                for index in recipe["mixed"][member.filename]:
                    lines[index] = lines[index].replace(b"\n", b"\r\n")
                data = b"".join(lines)
            path.write_bytes(data)
    for name, digest in recipe["sha256"].items():
        if sha(root / name) != digest:
            raise ValueError("Source drift: " + name)
    out = root / "dist"
    run(
        sys.executable,
        "-m",
        "build",
        "--no-isolation",
        "--outdir",
        "dist",
        "sdks/python",
    )
    wheel = f"eon_ers_python-{version}-py3-none-any.whl"
    verify(out / wheel, "python/" + wheel)
    tar = f"eon_ers_python-{version}.tar.gz"
    normalize_sdist(out / tar, out / "normalized.tar.gz")
    verify(out / "normalized.tar.gz", "python/" + tar)
    run("npm.cmd", "ci", "--ignore-scripts", "--no-audit", "--offline")
    run("npm.cmd", "run", "build")
    run("npm.cmd", "pack", "-w", "@ovic-labs/eon-ers", "--pack-destination", "dist")
    npm = f"ovic-labs-eon-ers-{version}.tgz"
    verify(out / npm, "typescript/" + npm)
    source = {
        k: root / k
        for k in recipe["sha256"]
        if k.startswith("sdks/cpp/")
        or k
        in (
            "LICENSE",
            "NOTICE",
            "examples/release/main.cpp",
            "examples/release/CMakeLists.txt",
        )
    }
    archive(out / "source.zip", source)
    verify(out / "source.zip", f"cpp/EonERS-{version}-source.zip")
    run(
        "cmake",
        "-S",
        "sdks/cpp",
        "-B",
        "build",
        "-G",
        "Ninja",
        "-DCMAKE_CXX_COMPILER=clang++.exe",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DBUILD_TESTING=OFF",
    )
    run("cmake", "--install", "build", "--prefix", str(root / "prefix"))
    archive(out / "prefix.zip", tree(root / "prefix"))
    verify(out / "prefix.zip", f"cpp/EonERS-{version}-windows-x64.zip")

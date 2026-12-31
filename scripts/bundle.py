"""Stage internal Windows release assets, with a separate offline cache."""

import gzip
import hashlib
import io
import json
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from version_gate import check_version

root = Path("release")
dist = Path("build/p7dist")
version = check_version()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


def archive(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as out:
        for name, file in sorted(items.items()):
            if file.is_symlink() or not file.is_file() or name.endswith(".eon"):
                raise ValueError(name)
            out.writestr(
                zipfile.ZipInfo(name),
                file.read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
            )


def tree(folder):
    return {
        p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()
    }


def normalize_sdist(source, dest):
    # Preserve regular file contents, eliminate archive timestamps and owner names.
    with (
        tarfile.open(source) as src,
        dest.open("wb") as f,
        gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w") as out,
    ):
        for m in sorted(src, key=lambda item: item.name):
            if not m.isfile():
                continue
            info = tarfile.TarInfo(m.name)
            info.size = m.size
            out.addfile(info, io.BytesIO(src.extractfile(m).read()))


def models():
    from eon_ers.catalog import Catalog

    c = Catalog("tests/models/registry")
    rows = []
    for ref in c.refs:
        path = c.artifact(ref)
        report = c.inspect(ref.model_id)
        if not report["compatible"] or report["scope"] != "synthetic":
            raise ValueError("Untrusted fixture")
        m = json.loads(path.with_name("manifest.json").read_text())
        rows.append(
            dict(
                **report,
                manifest_sha256=ref.manifest_pin,
                size_bytes=path.stat().st_size,
                architecture=m["architecture"],
                provenance=m["dataset"],
                license=m["license"],
                training=m["config"],
                evaluation=m["evaluation"]["test"],
                labels=m["labels"],
                input="16x16 normalized grid",
                output_schema="recognition/result 1.0.0",
                sdk=version,
                experimental=True,
                internally_evaluated=True,
                independently_validated=False,
                release_approved=False,
                limitations="Generated icons or tones only. No human inference.",
            )
        )
    write(root / "models/index.json", dict(format="EON3", download=None, models=rows))


def stage():
    if platform.system() != "Windows" or platform.machine().lower() not in (
        "amd64",
        "x86_64",
    ):
        raise SystemExit("Requires Windows x64")
    subprocess.run([sys.executable, "scripts/release_check.py", dist], check=True)
    for folder in (
        "python",
        "cpp",
        "typescript",
        "offline",
        "verification",
        "sbom",
        "notes",
    ):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for name in (
        f"eon_ers_python-{version}-py3-none-any.whl",
        f"ovic-labs-eon-ers-{version}.tgz",
    ):
        shutil.copyfile(
            dist / name,
            root / ("python" if name.endswith(".whl") else "typescript") / name,
        )
    sdist = f"eon_ers_python-{version}.tar.gz"
    normalize_sdist(dist / sdist, root / "python" / sdist)
    prefix = tree(Path("build/p7install"))
    if version not in prefix["lib/cmake/EonERS/EonERSConfigVersion.cmake"].read_text():
        raise ValueError("CMake version")
    archive(root / f"cpp/EonERS-{version}-windows-x64.zip", prefix)
    files = subprocess.check_output(
        [
            "git",
            "ls-files",
            "sdks/cpp",
            "LICENSE",
            "NOTICE",
            "examples/release/main.cpp",
            "examples/release/CMakeLists.txt",
        ],
        text=True,
    ).splitlines()
    archive(
        root / f"cpp/EonERS-{version}-source.zip", {name: Path(name) for name in files}
    )
    for p in Path("build/p7wheels").glob("*.whl"):
        if not p.name.startswith(("pip-", "setuptools-")):
            shutil.copyfile(p, root / "offline" / p.name)
    docs = tree(Path("examples/release"))
    docs["demo.mjs"] = Path("build/p7js/demo.mjs")
    docs.update(
        {"profiles/" + k: v for k, v in tree(Path("deployment/profiles")).items()}
    )
    for name in (
        "LICENSE",
        "NOTICE",
        "SECURITY.md",
        "THIRD_PARTY_NOTICES.md",
    ):
        docs[Path(name).name] = Path(name)
    docs["GUIDE.md"] = Path("README.md")
    docs.update(
        {
            "schemas/" + k: v
            for k, v in tree(Path("schemas")).items()
            if k.endswith(".json")
        }
    )
    archive(root / f"developer-kit-{version}.zip", docs)
    models()


if __name__ == "__main__":
    stage()

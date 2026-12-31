"""Reinstall directly from the sealed private kit without a network or pip bootstrap."""

import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

root = Path.cwd()
archive = root / "build/ERS-0.6.1-internal-windows-x64.zip"
with archive.open("rb") as src:
    if (
        hashlib.file_digest(src, "sha256").hexdigest()
        != "6d0dce95a875cde14a108409bd4a1acb9f78518addab5fde2f792c6435b0b08f"
    ):
        raise ValueError("Check the trusted archive digest")
env = os.environ.copy()
env.pop("PYTHONPATH", None)
env.update(UV_OFFLINE="1", UV_NO_CACHE="1", PYTHONNOUSERSITE="1")
with tempfile.TemporaryDirectory() as temp:
    work = Path(temp)
    with zipfile.ZipFile(archive) as z:
        z.extractall(work)
    with zipfile.ZipFile(work / "release/developer-kit-0.6.1.zip") as z:
        z.extractall(work)
    py = work / "env/Scripts/python.exe"

    def run(*cmd):
        subprocess.run(cmd, cwd=work, env=env, check=True, timeout=180)

    run("uv", "venv", "--python", sys.executable, "env")
    run(
        "uv",
        "pip",
        "install",
        "--python",
        py,
        "--no-index",
        "--find-links",
        "release/offline",
        "--find-links",
        "release/python",
        "eon-ers-python[media]==0.6.1",
    )
    run("uv", "pip", "check", "--python", py)
    run(
        py,
        "-c",
        "import importlib.util,eon_ers;assert eon_ers.__version__=='0.6.1' and not importlib.util.find_spec('pip') and not importlib.util.find_spec('setuptools')",
    )
    import shutil

    shutil.copytree(root / "tests/models/registry", work / "registry")
    run(py, "demo.py", "registry")
    run("uv", "pip", "uninstall", "--python", py, "eon-ers-python")
    run(
        py, "-c", "import importlib.util;assert not importlib.util.find_spec('eon_ers')"
    )

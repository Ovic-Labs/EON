"""Build private distributions and install into a fresh local consumer tree."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run(*cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True, timeout=150)


def main():
    root = Path.cwd()
    folder = root / "build/ems"
    folder.mkdir(parents=True, exist_ok=True)
    dist = Path(tempfile.mkdtemp(dir=folder, prefix="consumer-"))
    pip = [sys.executable, "-m", "pip", "--disable-pip-version-check"]
    os.environ["SOURCE_DATE_EPOCH"] = "1704067200"
    pkg = dist / "source"
    shutil.copytree(
        "ems/python",
        pkg,
        ignore=shutil.ignore_patterns("__pycache__", "*.egg-info", "build", "dist"),
    )
    run(
        *pip,
        "wheel",
        "--no-index",
        "--no-deps",
        "--no-build-isolation",
        "-w",
        dist,
        pkg,
    )
    wheel = next(dist.glob("*.whl"))
    run(*pip, "install", "--no-index", "--no-deps", "--target", dist / "python", wheel)
    npm = "npm.cmd" if os.name == "nt" else "npm"
    run(npm, "--prefix", "ems/typescript", "run", "build")

    def pack(src):
        return (
            dist
            / subprocess.check_output(
                [
                    npm,
                    "pack",
                    "--offline",
                    "--silent",
                    "--ignore-scripts",
                    "--pack-destination",
                    dist,
                ],
                cwd=src,
                text=True,
            ).strip()
        )

    npmfile = pack(root / "ems/typescript")
    # Resolve only the already installed lockfile dependencies, offline.
    deps = {}

    def visit(src):
        meta = json.loads((src / "package.json").read_text())
        for name in meta.get("dependencies", {}):
            if name not in deps:
                sub = root / "node_modules" / name
                deps[name] = pack(sub)
                visit(sub)

    visit(root / "ems/typescript")
    (dist / "package.json").write_text('{"private":true}')
    run(
        npm,
        "install",
        "--offline",
        "--ignore-scripts",
        "--no-audit",
        "--no-fund",
        npmfile,
        *deps.values(),
        cwd=dist,
    )
    shutil.copy2("ems/examples/public_client.ts", dist)
    run(
        root / "node_modules/.bin" / ("tsc.cmd" if os.name == "nt" else "tsc"),
        "--strict",
        "--module",
        "Node16",
        "--target",
        "es2022",
        "--noEmit",
        "public_client.ts",
        cwd=dist,
    )
    print("Installed TypeScript declaration consumer passed")
    shutil.copy2("ems/api_tests/node-consumer.cjs", dist)
    (folder / "consumer-location.txt").write_text(str(dist))
    print("Installed", wheel.name, npmfile.name, "to", dist.name)


if __name__ == "__main__":
    main()

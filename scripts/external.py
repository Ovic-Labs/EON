"""Exercise kit and installed packages outside the checkout on Windows."""

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from version_gate import check_version

repo = Path.cwd()
release = repo / "release"
v = check_version()
env = os.environ.copy()
for key in ("PYTHONPATH", "NODE_PATH", "VIRTUAL_ENV"):
    env.pop(key, None)
env.update(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONNOUSERSITE="1")
results = []


def run(*args, expect=0, tools=False):
    argv = list(map(str, args))
    if argv[0].startswith(("out/", "env/")):
        argv[0] = str(work / argv[0])
    t = time.perf_counter()
    p = subprocess.run(
        argv,
        cwd=work,
        env=os.environ if tools else env,
        timeout=180,
        text=True,
        capture_output=True,
    )
    results.append(
        dict(
            argv=[
                a.replace(str(repo), "<repo>").replace(str(work), "<tmp>") for a in argv
            ],
            seconds=round(time.perf_counter() - t, 3),
            expected=expect,
            actual=p.returncode,
        )
    )
    print(argv[0], p.returncode, flush=True)
    if p.returncode != expect:
        print(p.stdout[-1000:], p.stderr[-1000:])
        raise SystemExit("External consumer failure")
    return p.stdout


def install_python():
    run(sys.executable, "-m", "venv", "env")
    py = "env/Scripts/python.exe"
    cli = "env/Scripts/eon-ers.exe"
    pip = [
        py,
        "-m",
        "pip",
        "install",
        "--no-index",
        "--find-links",
        release / "offline",
        "--find-links",
        release / "python",
    ]
    run(*pip, "eon-ers-python[media]==" + v)
    run(py, "-m", "pip", "check")
    run(cli, "doctor", expect=1)
    run(py, "demo.py", "absent", expect=1)
    run(py, "demo.py", "registry")
    run(
        py,
        "-c",
        f"import eon_ers;assert eon_ers.__version__=='{v}' and 'site-packages' in eon_ers.__file__",
    )
    if json.loads(run(cli, "version"))["sdk_version"] != v:
        raise ValueError("CLI version")
    for p in sorted((work / "profiles").glob("*.json")):
        data = json.loads(p.read_text())
        data["runtime"]["model_directory"] = "registry"
        (work / p.name).write_text(json.dumps(data))
        status = json.loads(run(cli, "--config", p.name, "--experimental", "doctor"))
        if not status["inference_ready"]:
            raise ValueError("Missing model")
    ready = [cli, "--config", "offline.json", "--experimental", "readiness"]
    run(*ready)
    weight = work / "registry/ers-vision-synthetic/0.1.0/weights.eon"
    original = weight.read_bytes()
    weight.write_bytes(original[:-1])
    run(*ready, expect=2)
    weight.write_bytes(original)
    run(*ready)
    pkg = "eon-ers-python==" + v
    run(*pip, "--force-reinstall", "--no-deps", pkg)
    old = repo / "build/p6dist/eon_ers_python-0.6.0-py3-none-any.whl"
    if old.exists():
        run(*pip, "--no-deps", old)
        run(py, "demo.py", "registry")
        damaged = work / f"eon_ers_python-{v}-py3-none-any.whl"
        damaged.write_bytes(b"PK")
        run(*pip, "--no-deps", damaged.name, expect=1)
        run(py, "demo.py", "registry")
        run(*pip, "--no-deps", pkg)
        run(*ready)
        run(*pip, "--no-deps", old)
        run(*ready)
        run(*pip, "--no-deps", pkg)
        run(py, "demo.py", "registry")
    run(py, "-m", "pip", "uninstall", "-y", "eon-ers-python")
    run(
        py,
        "-c",
        "import importlib.util;assert importlib.util.find_spec('eon_ers') is None",
    )


def native():
    with zipfile.ZipFile(release / f"cpp/EonERS-{v}-windows-x64.zip") as z:
        z.extractall(work / "prefix")
    run(
        "cmake",
        "-S",
        ".",
        "-B",
        "out",
        "-G",
        "Ninja",
        "-DCMAKE_CXX_COMPILER=clang++.exe",
        "-DCMAKE_PREFIX_PATH=" + str(work / "prefix"),
        "-DCMAKE_BUILD_TYPE=Release",
        tools=True,
    )
    run("cmake", "--build", "out", tools=True)
    run("out/ers_demo.exe", "absent", expect=1)
    if v not in run("out/ers_demo.exe", "registry"):
        raise ValueError("C++ version")


def node():
    run(
        "npm.cmd",
        "install",
        "--prefix",
        ".",
        "--offline",
        "--ignore-scripts",
        "--no-audit",
        release / f"typescript/ovic-labs-eon-ers-{v}.tgz",
    )
    run(
        "node",
        repo / "node_modules/typescript/bin/tsc",
        "--strict",
        "--target",
        "es2022",
        "--module",
        "nodenext",
        "--typeRoots",
        repo / "node_modules/@types",
        "--types",
        "node",
        "--noEmit",
        "demo.mts",
    )
    run("node", "demo.mjs", "absent", expect=1)
    if v not in run("node", "demo.mjs", "registry"):
        raise ValueError("Node version")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        if work.is_relative_to(repo):
            raise ValueError("Use external TEMP")
        with zipfile.ZipFile(release / f"developer-kit-{v}.zip") as z:
            z.extractall(work)
        shutil.copytree(repo / "tests/models/registry", work / "registry")
        for task in (install_python, native, node):
            if len(sys.argv) > 1 and task.__name__ not in sys.argv[1:]:
                continue
            results.clear()
            task()
            path = release / "verification" / (task.__name__ + ".json")
            path.write_text(
                json.dumps(
                    dict(
                        system=platform.platform(),
                        python=platform.python_version(),
                        runs=results,
                    ),
                    indent=2,
                )
                + "\n"
            )

"""Check every release binding against VERSION and optional proposed tag."""

import json
import re
import sys
from pathlib import Path


def check_version(tag=None):
    version = Path("VERSION").read_text().strip()
    if (
        not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version)
        or tag is not None
        and tag != "v" + version
    ):
        raise ValueError("Invalid version or tag")
    for path, token in {
        "CMakeLists.txt": "VERSION @ LANGUAGES",
        "sdks/cpp/CMakeLists.txt": "VERSION @ LANGUAGES",
        "sdks/cpp/include/eon_ers/ers.hpp": 'version = "@"',
        "sdks/python/src/eon_ers/__init__.py": '__version__ = "@"',
        "sdks/python/src/eon_ers/engine/registry.py": 'runtime="@ CPU"',
        "sdks/javascript/src/index.ts": 'export const version = "@"',
        "sdks/python/README.md": "ERS Python @",
        "README.md": "ERS @ and EMS",
        "CHANGELOG.md": "# @ (internal)",
        "pyproject.toml": 'version = "@"',
        "sdks/python/pyproject.toml": 'version = "@"',
    }.items():
        if token.replace("@", version) not in Path(path).read_text(encoding="utf8"):
            raise ValueError("Version drift: " + path)
    for package in (
        json.loads(Path("sdks/javascript/package.json").read_text()),
        json.loads(Path("package-lock.json").read_text())["packages"][
            "sdks/javascript"
        ],
    ):
        if (package["name"], package["version"]) != ("@ovic-labs/eon-ers", version):
            raise ValueError("Node package drift")
    return version


if __name__ == "__main__":
    print(check_version(*sys.argv[1:]))

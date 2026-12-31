"""Validate repository metadata, workflow shape and local documentation links."""

import json
import re
import tomllib
from pathlib import Path

import yaml

root = Path(__file__).resolve().parents[1]


def read(path):
    return (root / path).read_text(encoding="utf-8")


def require(condition, detail):
    if not condition:
        raise SystemExit(str(detail))


version = read("VERSION").strip()
require(
    tomllib.loads(read("sdks/python/pyproject.toml"))["project"]["version"] == version,
    "Python version mismatch",
)
require(
    json.loads(read("sdks/javascript/package.json"))["version"] == version,
    "Node version mismatch",
)
require(
    f"VERSION {version} " in read("sdks/cpp/CMakeLists.txt"), "CMake version mismatch"
)
for name in ("ci", "cpp", "javascript", "python", "quality", "security", "release"):
    workflow = yaml.load(read(f".github/workflows/{name}.yml"), Loader=yaml.BaseLoader)
    require(workflow["on"] and workflow["jobs"], name)
    for job in workflow["jobs"].values():
        require(
            job["steps"]
            and not any("continue-on-error" in step for step in job["steps"]),
            name,
        )
for file in (
    "README.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "THIRD_PARTY_NOTICES.md",
    "schemas/input/audio.schema.json",
    "sdks/python/README.md",
    "sdks/javascript/README.md",
):
    require(read(file).strip(), file)
docs = list(root.glob("*.md"))
for folder in (
    "docs",
    "packages",
    ".github",
    "sdks",
    "examples",
    "deployment",
    "release",
    "ems",
):
    docs.extend((root / folder).rglob("*.md"))
for doc in docs:
    for link in re.findall(r"\]\(([^)#]+)", read(doc)):
        if "://" not in link:
            require(
                (doc.parent / link).exists(), f"Broken link in {doc.name} to {link}"
            )
print(
    f"Checked {len(docs)} Markdown files, seven workflows and package versions {version}"
)

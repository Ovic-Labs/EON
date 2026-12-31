"""Identify the EMS source independently of the containing ERS Git commit."""

import argparse
from hashlib import sha256
from pathlib import Path

MANIFEST = Path("ems-source.sha256")


def inventory():
    for path in sorted(Path("ems").rglob("*"), key=lambda p: p.as_posix()):
        if not path.is_file() or any(
            x
            in {
                "__pycache__",
                "node_modules",
                "dist",
                "build",
                ".pytest_cache",
                ".ruff_cache",
                ".mypy_cache",
            }
            or x.endswith(".egg-info")
            for x in path.parts
        ):
            continue
        if path.is_symlink():
            raise ValueError("Unexpected source symlink")
        yield f"{sha256(path.read_bytes()).hexdigest()}  {path.as_posix()}\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    body = "".join(inventory())
    if args.write:
        MANIFEST.write_text(body, encoding="utf-8", newline="\n")
    if not body or body != MANIFEST.read_text(encoding="utf-8"):
        raise SystemExit("EMS source inventory mismatch")
    print(f"Verified {len(body.splitlines())} EMS source files")

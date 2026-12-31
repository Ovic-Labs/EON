"""CycloneDX 1.5, installed Python environment and locked npm dependencies."""

import hashlib
import json
import sys
from importlib.metadata import distributions
from pathlib import Path
from urllib.parse import quote

components = {}


def add(kind, name, version, license_text):
    ref = f"pkg:{kind}/{quote(name, safe='/')}@{version}"
    if not license_text or license_text == "UNKNOWN":
        license_text = "REVIEW REQUIRED"
    if any(term in license_text.upper() for term in ("AGPL", "SSPL")):
        raise SystemExit(f"Restricted license requires explicit review: {name}")
    components[ref] = dict(
        type="library",
        name=name,
        version=version,
        purl=ref,
        licenses=[dict(license=dict(name=license_text))],
    )


for dist in distributions():
    m = dist.metadata
    if m["Name"].lower() == "eon-ers-python":
        continue
    lic = (
        m.get("License-Expression")
        or m.get("License")
        or next(
            (
                c.split(" :: ")[-1]
                for c in m.get_all("Classifier", [])
                if c.startswith("License ::")
            ),
            None,
        )
    )
    add(
        "pypi",
        m["Name"].lower().replace("_", "-"),
        dist.version,
        lic.splitlines()[0][:160] if lic else None,
    )
for path, meta in json.loads(Path("package-lock.json").read_text())["packages"].items():
    if not path or meta.get("link") or not path.startswith("node_modules/"):
        continue
    if not meta.get("integrity", "").startswith("sha512-"):
        raise SystemExit("Missing registry integrity " + path)
    add("npm", path.split("node_modules/")[-1], meta["version"], meta.get("license"))
result = dict(
    bomFormat="CycloneDX",
    specVersion="1.5",
    version=1,
    metadata=dict(
        component=dict(
            type="library",
            name="ovic-eon-ers",
            version=Path("VERSION").read_text().strip(),
        )
    ),
    components=[components[k] for k in sorted(components)],
)
dest = Path(sys.argv[1])
dest.write_text(json.dumps(result, indent=2) + "\n")
for f in sorted(Path(sys.argv[2]).iterdir()):
    if f.is_file():
        print(hashlib.sha256(f.read_bytes()).hexdigest(), f.name)
print(
    "Components",
    len(components),
    "manual license reviews",
    dest.read_text().count("REVIEW REQUIRED"),
)

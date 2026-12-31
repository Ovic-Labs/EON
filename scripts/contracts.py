"""Make the canonical data schemas available to offline wheel consumers."""

import json
import sys
from pathlib import Path

target = Path("sdks/python/src/eon_ers/media/contracts.json")
contracts = {
    p.name.split(".")[0]: json.loads(p.read_text())
    for d in ["dataset", "annotations", "processing"]
    for p in Path("schemas", d).glob("*.json")
}
data = json.dumps(contracts, sort_keys=True, indent=2) + "\n"
if "--check" in sys.argv:
    if target.read_text() != data:
        raise SystemExit("Run python scripts/contracts.py")
else:
    target.write_text(data, encoding="utf8", newline="\n")

sdk_target = target.parents[1] / "sdk_contracts.json"
sdk_docs = {
    p.name.split(".")[0]: json.loads(p.read_text())
    for folder in ("sdk", "multimodal", "recognition", "errors")
    for p in Path("schemas", folder).glob("*.schema.json")
}
sdk_text = json.dumps(sdk_docs, sort_keys=True, indent=2) + "\n"
if "--check" in sys.argv:
    if sdk_target.read_text() != sdk_text:
        raise SystemExit("Refresh SDK contracts")
else:
    sdk_target.write_text(sdk_text, encoding="utf8", newline="\n")

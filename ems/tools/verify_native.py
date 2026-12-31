"""Exercise public C++ types and validate the emitted wire values with Python."""

import json
import subprocess
import sys
from pathlib import Path

from eon_ems import defaults, validate


def main() -> None:
    data = subprocess.check_output([Path(sys.argv[1]).resolve()], timeout=15)
    records = json.loads(data)
    if (
        set(records) != {"Health", "Config", "Observation", "Result"}
        or records["Config"] != defaults()
    ):
        raise ValueError("EMS native contract drift")
    for name, value in records.items():
        validate(name, value)
    print("Python accepted all four native wire records and exact defaults")
    target = Path(__file__).resolve().parents[2] / "build/ems/native.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


if __name__ == "__main__":
    main()

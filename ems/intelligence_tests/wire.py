"""One real service exchange using both compiled consumer interfaces."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from eon_ems.intelligence import Intelligence
from eon_ems.intelligence.api import API
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import SQLiteStore

from .helpers import OPT, A, add


def main():
    root = Path(__file__).resolve().parents[2]
    exe = (
        root
        / "build/ems/cpp"
        / ("ems_intelligence.exe" if sys.platform == "win32" else "ems_intelligence")
    )
    native = subprocess.check_output([exe], timeout=10)
    for path in (
        "ems/typescript/src/intelligence.ts",
        "ems/cpp/include/eon_ems/intelligence.hpp",
    ):
        source = (root / path).read_text(encoding="utf8")
        assert all('"' + name + '"' in source for name in API)
    with TemporaryDirectory() as tmp:
        db = SQLiteStore(Path(tmp) / "wire", os.urandom(32), create=True, ttl=600)
        core = MemoryEngine(db, Policy(True))
        for n in range(3):
            add(core, n)
        intel = Intelligence(core, A, OPT)
        count = 0
        with subprocess.Popen(
            ["node", "ems/typescript/intelligence-wire.cjs"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as child:
            for line in child.stdout:
                cmd = json.loads(line)
                if cmd["op"] == "rank_relevant_memories":
                    assert cmd == json.loads(native)
                    count += 1
                    line = native
                child.stdin.write(intel.handle(line) + b"\n")
                child.stdin.flush()
            assert child.wait(timeout=30) == 0 and count == 1
        assert intel.metrics()["associations_created"] == 1
        db.close()
        print(
            "C++ request = TS rank command. Python SQLite response, ranking, association creation, update, stale edit and reconstruction passed."
        )


if __name__ == "__main__":
    main()

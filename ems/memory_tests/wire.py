"""Private pipe test of compiled C++ request, Python service and JS SDK."""

import base64
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from eon_ems.memory import MemoryEngine, Policy
from eon_ems.memory.service import MemoryService
from eon_ems.storage import SQLiteStore

from ems.storage_tests.test_storage import A, delivery


def main():
    with TemporaryDirectory() as tmp:
        store = SQLiteStore(Path(tmp) / "wire", os.urandom(32), ttl=600, create=True)
        engine = MemoryEngine(store, Policy(True))
        service = MemoryService(engine)
        d = delivery()
        native_count = 0
        with subprocess.Popen(
            ["node", "ems/typescript/memory-wire.cjs"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as child:

            def reply(data):
                child.stdin.write(data + b"\n")
                child.stdin.flush()

            reply(
                json.dumps(
                    dict(
                        response_b64=base64.b64encode(d.response).decode(),
                        context=d.context,
                        ers_version=d.ers_version,
                    )
                ).encode()
            )
            for line in child.stdout:
                command = json.loads(line)
                if command["op"] == "get":
                    native = subprocess.check_output(
                        ["build/ems/cpp/ems_memory.exe", command["id"]], timeout=10
                    )
                    assert command == json.loads(native)
                    native_count += 1
                    line = native
                reply(service.handle(A, line))
            assert child.wait(timeout=30) == 0
        assert (
            native_count == 1
            and engine.metrics()["created"] == 1
            and engine.metrics()["updated"] == 1
        )
        store.close()
        print(
            "C++ request, Python memory service and TypeScript process/get/list/update/history/conflict checks passed"
        )


if __name__ == "__main__":
    main()

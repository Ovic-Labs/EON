"""Round-trip a compiled native request and typed JS consumer against SQLite."""

import base64
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from eon_ems.storage import SQLiteStore, StorageService

from .test_storage import A, delivery


def main():
    with TemporaryDirectory() as tmp:
        db = SQLiteStore(Path(tmp) / "wire", os.urandom(32), create=True, ttl=600)
        host = StorageService(db)
        native = subprocess.check_output(["build/ems/cpp/ems_storage.exe"])
        d = delivery()
        with subprocess.Popen(
            ["node", "ems/typescript/wire.cjs"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as child:

            def reply(payload):
                child.stdin.write(payload + b"\n")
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
                if json.loads(line)["op"] == "list":
                    assert json.loads(native) == json.loads(line)
                    line = native
                reply(host.handle(A, line))
            assert child.wait(timeout=20) == 0
        assert {"STORED", "DUPLICATE", "COMPLETED", "LIST"} <= {
            e["action"] for e in db.audit(A)
        }
        print(
            "C++ list -> Python SQLite -> TypeScript page and JS ingest, retry, get, restricted access, status, erase passed"
        )
        db.close()


if __name__ == "__main__":
    main()

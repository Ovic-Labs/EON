"""Offline wheel check in two independent interpreters with a synthetic contract fixture."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ems.storage_tests.test_storage import delivery

CHILD = """
import sys
from pathlib import Path

wheel, db_path, mode = sys.argv[1:4]
sys.path.insert(0,wheel)
import eon_ems
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import SQLiteStore, Delivery, Access
from eon_ems import Context,Grant,verify_source

assert eon_ems.__file__.startswith(wheel)
assert not eon_ems.EMS().health()["storage"]
data=sys.stdin.buffer.read()
key,raw=data[:32],data[32:]
a=Access(Grant("packaged","restart",True,True),read=True,write=True,review=True,delete=True)
ctx=Context(schema_version="1.0.0",session_id="packaged",interaction_id="restart",sequence=1,environment="APPLICATION",application_tag=None,related_event_ids=[])
store=SQLiteStore(Path(db_path),key,ttl=600,create=mode=="create")
engine=MemoryEngine(store, Policy(allow_uncertain=True))
d=Delivery(raw,ctx,"0.1.0")
if mode=="create":
    r=engine.create_memory(a,d)
    assert r["status"]=="MEMORY_CREATED_WITH_UNCERTAINTY",r["error"]
    assert engine.associate_context(a,r["id"],1,"INTERACTION","packaged")["status"]=="OK"
    print(r["id"])
else:
    mid=sys.argv[4]
    r=engine.get_memory(a,mid)
    assert r["status"]=="OK" and r["result"]["version"]==2
    assert verify_source(r["result"]["evidence"],raw,a.grant)
    retry=engine.process_event(a,d)
    assert retry["status"]=="MEMORY_ALREADY_EXISTS" and retry["id"]==mid
    deletion=store.request_deletion(a,r["result"]["evidence_reference"])
    assert store.execute_deletion(a,deletion)=="COMPLETED"
    assert engine.get_memory(a,mid)["error"]=="NOT_FOUND"
    assert store.health()=="AVAILABLE"
store.close()
"""


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copytree(
            "ems/python/src",
            root / "src",
            ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"),
        )
        shutil.copy2("ems/python/pyproject.toml", root)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--no-index",
                "--no-build-isolation",
                "--disable-pip-version-check",
                "-q",
                ".",
            ],
            cwd=root,
            check=True,
        )
        wheel = next(root.glob("*.whl"))
        print(wheel.name, hashlib.sha256(wheel.read_bytes()).hexdigest())
        data = os.urandom(32) + delivery().response
        cmd = [sys.executable, "-I", "-c", CHILD, str(wheel), str(root / "engine.db")]
        mid = (
            subprocess.check_output([*cmd, "create"], cwd=root, input=data, timeout=60)
            .decode()
            .strip()
        )
        assert len(mid) == 32
        subprocess.run(
            [*cmd, "reopen", mid], cwd=root, input=data, check=True, timeout=60
        )
        print(
            "Offline package verified in two isolated Python processes. Formation, context, restart, evidence integrity, idempotency, deletion and health passed."
        )


if __name__ == "__main__":
    main()

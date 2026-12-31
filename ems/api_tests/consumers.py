"""Installed clients must agree on the exact memory and ERS event IDs."""

import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

from eon_ems.public import APIError

from ems.storage_tests.test_storage import delivery

from .helpers import host
from .test_api import send


def check(c, clients, server, url, d):
    receipt = send(clients["ERS"], d)
    assert receipt["data"]["status"] == "MEMORY_CREATED_WITH_UNCERTAINTY"
    mid = receipt["data"]["memory_id"]
    assert send(clients["ERS"], d)["data"]["status"] == "MEMORY_ALREADY_EXISTS"
    source = json.loads(d.response)["id"]
    from eon_ems import verify_source

    operator = next(p for p in server.directory.entries if p.role == "OPERATOR")
    assert verify_source(
        c.get_memory(mid)["evidence"], d.response, operator.access.grant
    )
    print("Uncertain memory, original ERS response and exact retry verified")
    c.call("create_episode", ids=[mid], tag="engineering")
    expected = mid + " " + source
    for role, op, params in [
        ("ERE", "get_memory", dict(memory_id=mid)),
        ("PSE", "get_context", dict(memory_id=mid)),
        ("SIE", "reconstruct_event_sequence", dict(around=mid)),
        ("ERG", "get_context", dict(memory_id=mid)),
        ("HBU", "reconstruct_context", dict(around=mid)),
    ]:
        assert clients[role].call(op, **params)
        try:
            clients[role].call("request_deletion", memory_id=mid)
        except APIError as exc:
            assert exc.status == 403
        else:
            raise AssertionError
    print("Five scoped identities read permitted context and denied deletion")
    folder = Path(Path("build/ems/consumer-location.txt").read_text())
    env = dict(
        os.environ,
        EMS_URL=url,
        EMS_TOKEN=c._token,
        EMS_ID=mid,
        PYTHONPATH=str(folder / "python"),
    )

    def run(args, **override):
        return subprocess.run(
            args, env={**env, **override}, capture_output=True, text=True, timeout=40
        )

    py = run(
        [
            sys.executable,
            "-c",
            """import os,eon_ems
assert eon_ems.__file__.startswith(os.environ["PYTHONPATH"])
from eon_ems.public import EMSClient
with EMSClient(os.environ["EMS_URL"],os.environ["EMS_TOKEN"]) as c:
    m=c.get_memory(os.environ["EMS_ID"])
    print(m["memory_id"],m["source_event_id"])""",
        ]
    )
    assert py.returncode == 0 and py.stdout.strip() == expected, py.stderr
    cmd = folder / "python/bin/ems.exe"
    cli = run([str(cmd), "--json", "health"])
    assert cli.returncode == 0 and json.loads(cli.stdout)["storage"] == "AVAILABLE", (
        cli.stderr
    )
    print("Installed Python wheel and CLI passed")
    cpp = ["build/ems/consumer/consumer.exe", str(server.server_port), mid]
    native = run(cpp)
    assert native.returncode == 0 and native.stdout.strip() == expected, (
        native.returncode,
        native.stderr,
    )
    assert (
        run(cpp, EMS_TOKEN=secrets.token_urlsafe(32)).stderr
        == "EMS_AUTHENTICATION_FAILED"
    )
    print("CMake installed C++ consumer passed")
    node = run(["node", str(folder / "node-consumer.cjs")])
    assert node.returncode == 0 and node.stdout.strip() == expected, node.stderr
    print("Installed Node package, auth, pagination and abort passed")
    # Force actual DB lock contention beyond both client deadlines.
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(server.service.core.store._path)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        short = run(cpp, EMS_SHORT="1")
        assert short.stderr == "EMS_REQUEST_TIMEOUT", short.stderr
        script = """const {EMSClient}=require('@ovic-labs/eon-ems');
        new EMSClient({url:process.env.EMS_URL,token:process.env.EMS_TOKEN,timeoutMs:1})
          .health().then(()=>process.exit(2)).catch(e=>console.log(e.code));"""
        timeout = subprocess.check_output(
            ["node", "-e", script], env=env, cwd=folder, text=True, timeout=20
        )
        assert timeout.strip() == "EMS_REQUEST_TIMEOUT"
        lock.rollback()
    print("C++ and Node timeouts passed under DB lock")
    rid = c.call("request_deletion", memory_id=mid)["deletion_id"]
    assert c.call("execute_deletion", deletion_id=rid)["status"] == "COMPLETED"
    assert not list(c.memories())
    assert run(cpp).stderr == "EMS_MEMORY_NOT_FOUND"
    print("Deletion verified across native and Python clients")


if __name__ == "__main__":
    with host() as env:
        check(*env, delivery())

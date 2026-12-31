import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from eon_ems.public import EMSClient
from eon_ems.public.contract import ARGS, GET, PREFIX, response_validator, validator
from jsonschema import Draft202012Validator


def test_openapi():
    spec = json.loads(Path("ems/schemas/ems-api-v1.json").read_bytes())
    assert set(spec["paths"]) == {PREFIX + k for k in ARGS}
    assert spec["security"] == [{"serviceToken": []}]
    for op in ARGS:
        method = "get" if op in GET else "post"
        route = spec["paths"][PREFIX + op][method]
        assert route["operationId"] == op
        for model in [validator(op), response_validator(op)]:
            Draft202012Validator.check_schema(
                {k: v for k, v in model.schema.items() if k != "$defs"}
            )
    for name in ["event", "reply"]:
        Draft202012Validator.check_schema(validator(name).schema)
        assert not validator(name).is_valid({})
    subprocess.run(
        [sys.executable, "ems/tools/public_api.py", "--check"], check=True, timeout=30
    )


def test_serve(tmp_path):
    config = dict(
        version="1",
        database=str(tmp_path / "db"),
        port=0,
        create=True,
        ttl=600,
        development=True,
        principals=[
            dict(
                identity="test",
                role="READER",
                session="lab",
                interaction="fixture",
                consent=True,
                token_env="EMS_TEST_TOKEN",
                expires=int(time.time()) + 300,
            )
        ],
    )
    path = tmp_path / "local.json"
    path.write_text(json.dumps(config))
    token = secrets.token_urlsafe(32)
    env = dict(os.environ, EMS_STORAGE_KEY=secrets.token_hex(32), EMS_TEST_TOKEN=token)
    args = [sys.executable, "-m", "eon_ems.public.cli", "serve", str(path)]
    for create in [True, False]:
        config["create"] = create
        path.write_text(json.dumps(config))
        with subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True
        ) as proc:
            try:
                line = proc.stdout.readline()
                assert line.startswith("EMS http://127.0.0.1:")
                url = line.split()[1].split("/api/")[0]
                c = EMSClient(url, token)
                assert c.health()["storage"] == "AVAILABLE"
                assert c.call("identity")["role"] == "READER"
            finally:
                proc.terminate()
                _, err = proc.communicate(timeout=15)
                assert token not in err and env["EMS_STORAGE_KEY"] not in err
    config["development"] = False
    path.write_text(json.dumps(config))
    assert subprocess.run(args, env=env, timeout=15).returncode == 2

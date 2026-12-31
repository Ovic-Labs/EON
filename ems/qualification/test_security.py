"""Exercise real bearer checks, bounded input and the supervised service."""

import json
import os
import secrets
import socket
import subprocess
import sys
import time
from http.client import HTTPConnection
from threading import Thread

import pytest
from eon_ems.public import APIError, EMSClient
from eon_ems.public.auth import Directory
from eon_ems.public.contract import PREFIX
from eon_ems.public.credentials import refresh, resolve
from eon_ems.storage import StorageError

from ems.api_tests.helpers import host
from ems.api_tests.test_boundary import issue_certificate


def spec(path):
    return dict(
        identity="test",
        role="OPERATOR",
        session="lab",
        interaction="probe",
        consent=True,
        expires=int(time.time()) + 600,
        token_file=str(path),
    )


def test_revocation_and_quota(tmp_path):
    key = secrets.token_bytes(32)
    path = tmp_path / "token"
    path.write_text(secrets.token_urlsafe())
    rows = [spec(path)]
    d = Directory(resolve(rows, key), rpm=1)
    old = "Bearer " + path.read_text()
    d.authenticate(old)
    path.write_text(secrets.token_urlsafe())
    refresh(d, rows, key)
    with pytest.raises(StorageError, match="EMS_AUTHENTICATION_FAILED"):
        d.authenticate(old)
    with pytest.raises(StorageError, match="EMS_RATE_LIMIT_EXCEEDED"):
        d.authenticate("Bearer " + path.read_text())
    path.write_text(key.hex().upper())
    with pytest.raises(StorageError, match="INVALID_CONFIG"):
        refresh(d, rows, key)
    assert not d.entries
    for row in [
        dict(token_env="ems_storage_key"),
        dict(token_file=str(path), token_env="ACCESS"),
        dict(token_file="relative"),
        dict(token_file=str(tmp_path)),
        dict(token="inline"),
    ]:
        with pytest.raises(StorageError, match="INVALID_CONFIG"):
            resolve([row], key)


def test_real_tls_launcher_rotation_and_failure(tmp_path):
    chain, certkey = issue_certificate(tmp_path)
    token = tmp_path / "token"
    token.write_text(secrets.token_urlsafe())
    cfg = tmp_path / "host.json"
    key = secrets.token_hex(32)
    cfg.write_text(
        json.dumps(
            dict(
                version="1",
                database=str(tmp_path / "db"),
                ttl=300,
                port=0,
                cert=str(chain),
                key_file=str(certkey),
                principals=[spec(token)],
                create=True,
            )
        )
    )
    cmd = [sys.executable, "-m", "eon_ems.public.cli", "serve", str(cfg)]
    with subprocess.Popen(
        cmd,
        env=dict(os.environ, EMS_STORAGE_KEY=key),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            lines = []
            reader = Thread(target=lambda: lines.append(proc.stdout.readline()))
            reader.start()
            reader.join(15)
            assert lines and lines[0].startswith("EMS https://127.0.0.1:")
            url = lines[0].split()[1].split(PREFIX)[0]
            old = EMSClient(url, token.read_text(), ca_file=str(chain))
            assert old.health()["storage"] == "AVAILABLE"
            replacement = tmp_path / "next"
            replacement.write_text(secrets.token_urlsafe())
            replacement.replace(token)
            new = EMSClient(url, token.read_text(), ca_file=str(chain))
            until = time.monotonic() + 6
            while True:
                try:
                    data = new.call("diagnostics")
                    break
                except APIError as exc:
                    assert exc.status == 401 and time.monotonic() < until
                    time.sleep(0.15)
            assert data["runtime"]["maintenance_ok"]
            with pytest.raises(APIError, match="EMS_AUTHENTICATION_FAILED"):
                old.health()
            # Temporarily withdraw this test database. Liveness must remain
            # available, and readiness must return after maintenance recovers.
            path = tmp_path / "db"
            offline = path.rename(tmp_path / "offline")
            try:
                time.sleep(1.35)
                assert new.call("health/live")["live"]
                with pytest.raises(APIError, match="EMS_SERVICE_UNAVAILABLE"):
                    new.call("health/ready")
                assert not path.exists()
            finally:
                offline.rename(path)
            until = time.monotonic() + 5
            while True:
                try:
                    counters = new.call("diagnostics")["runtime"]["counters"]
                    assert counters["maintenance_failed"] >= 1
                    break
                except APIError as exc:
                    assert exc.status == 503 and time.monotonic() < until
                    time.sleep(0.12)
            token.write_text("invalid")
            assert proc.wait(8) == 1
            logs = proc.stderr.read()
            assert "EMS maintenance unavailable" in logs
            assert all(
                x not in logs for x in (old._token, new._token, key, str(tmp_path))
            )
        finally:
            if proc.poll() is None:
                proc.kill()


def test_admission_and_readiness():
    with host() as (c, clients, s, _):
        h = HTTPConnection(*s.server_address, timeout=2)
        h.request(
            "POST", PREFIX + "create_memory", headers={"Content-Length": "500000"}
        )
        assert h.getresponse().status == 401
        h.close()
        s.admission.maintenance(False)
        assert c.call("health/live")["live"]
        with pytest.raises(APIError) as error:
            c.call("health/ready")
        assert error.value.status == 503
        s.admission.maintenance(True)
        assert c.call("health/ready")
        with pytest.raises(APIError) as error:
            clients["ERE"].call("diagnostics")
        assert error.value.status == 403
        info = c.call("diagnostics")["runtime"]
        assert info["counters"]["http_503"] == 1 and info["counters"]["http_401"] == 1
        assert info["maintenance_age_s"] is not None


def test_admission_deadline_and_overload():
    with host() as (c, _, s, _):
        s.admission.timeout = 0.25
        with socket.create_connection(s.server_address, timeout=2) as conn:
            conn.sendall(b"GET /")
            assert not conn.recv(1)
        assert s.admission.metrics()["counters"]["admission_timeout"] == 1
        for _ in range(16):
            assert s.slots.acquire(timeout=2)
        try:
            with socket.create_connection(s.server_address, timeout=2) as conn:
                assert not conn.recv(1)
        finally:
            for _ in range(16):
                s.slots.release()
        assert c.call("diagnostics")["runtime"]["counters"]["overload"] == 1


def test_shutdown_interrupts_partial_headers():
    with host() as (_, _, s, _):
        conn = socket.create_connection(s.server_address, timeout=3)
        conn.sendall(b"GET /")
        deadline = time.monotonic() + 2
        while not s.admission.metrics()["pending"]:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        start = time.monotonic()
    with conn:
        assert time.monotonic() - start < 3 and not conn.recv(1)
    assert s.active == 0 and s.admission.metrics()["counters"]["drained"] == 1

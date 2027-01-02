import ipaddress
import json
import logging
import secrets
import sqlite3
import ssl
import sys
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from threading import Thread

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from eon_ems.public import APIError, EMSClient
from eon_ems.public.cli import main
from eon_ems.public.contract import MAX, PREFIX, valid
from eon_ems.public.server import Server
from eon_ems.storage import StorageError

from .helpers import host, principal, running
from .test_api import send


def test_auth_scope_and_rotation(caplog):
    caplog.set_level(logging.INFO, logger="eon_ems.audit")
    with host() as (c, clients, s, u):
        x = send(c)["data"]["memory_id"]
        for name in ["PSE", "SIE", "ERS", "ERG", "HBU"]:
            with pytest.raises(APIError, match="EMS_PERMISSION_DENIED"):
                clients[name].get_memory(x)
        assert clients["ERE"].get_memory(x)["memory_id"] == x
        assert clients["PSE"].call("get_context", memory_id=x)
        assert clients["SIE"].call(
            "associate_context",
            memory_id=x,
            expected=1,
            tag="desk",
            level="INTERACTION",
        )
        assert clients["ERG"].call("get_context", memory_id=x)["tag"] == "desk"
        assert clients["HBU"].call("reconstruct_context")["records"]
        with pytest.raises(APIError, match="EMS_PERMISSION_DENIED"):
            clients["ERE"].call("request_deletion", memory_id=x)
        with pytest.raises(APIError, match="EMS_PERMISSION_DENIED"):
            clients["PSE"].call("events")
        with pytest.raises(APIError, match="EMS_AUTHENTICATION_FAILED"):
            clients["expired"].health()
        with pytest.raises(APIError, match="EMS_MEMORY_NOT_FOUND"):
            clients["foreign"].get_memory(x)
        assert clients["foreign"].call("events")["items"] == []
        assert list(clients["foreign"].memories()) == []
        with pytest.raises(APIError, match="EMS_PERMISSION_DENIED"):
            c.call("list_memories", session_id="other")
        fresh = principal("rotated", "OPERATOR")
        s.directory.replace([fresh])
        with pytest.raises(APIError, match="EMS_AUTHENTICATION_FAILED"):
            c.health()
        assert EMSClient(u, fresh.token).health()
        assert (
            "PSE" in caplog.text
            and x not in caplog.text
            and c._token not in caplog.text
            and fresh.token not in repr(fresh)
        )


@pytest.mark.parametrize("rid", ["0" * 31 + "b", "f" * 32, "z" * 32, "0" * 33])
def test_response_id(rid):
    with (
        host() as (c, _, s, _),
        closing(HTTPConnection("127.0.0.1", s.server_port)) as h,
    ):
        h.request(
            "GET",
            PREFIX + "health",
            headers={"Authorization": "Bearer " + c._token, "X-Request-ID": rid},
        )
        response = h.getresponse()
        body = json.loads(response.read())
        assert response.headers.get_all("X-Request-ID") == [body["request_id"]]
        if rid in ("0" * 31 + "b", "f" * 32):
            assert response.status == 200 and body["request_id"] == rid
        else:
            assert response.status == 400 and body["request_id"] != rid


def test_raw_request_guards():
    with host() as (c, _, s, u):

        def query(headers=None, body=b"{}", path="list_memories"):
            with closing(HTTPConnection("127.0.0.1", s.server_port)) as h:
                h.request(
                    "POST",
                    PREFIX + path,
                    body,
                    {
                        "Authorization": "Bearer " + c._token,
                        "Content-Type": "application/json",
                        **(headers or {}),
                    },
                )
                r = h.getresponse()
                data = json.loads(r.read())
                assert valid("reply", data) and data["data"] is None
                assert c._token not in str(data) and "sensitive" not in str(data)
                return r.status

        assert query({"Authorization": ""}) == 401
        with closing(HTTPConnection("127.0.0.1", s.server_port)) as h:
            h.request("GET", PREFIX + "health")
            assert h.getresponse().status == 401
        assert query({"Authorization": "Bearer " + secrets.token_hex(32)}) == 401
        assert query({"X-EMS-Schema": "2"}) == 400
        assert query({"Content-Length": str(MAX + 1)}) == 413
        assert query({"Origin": "https://invalid.example"}) == 400
        assert query({"Host": "foreign.example"}) == 400
        assert query(body=b'{"grant":true}') == 400
        assert query(body=b'{"limit":1,"limit":2}') == 400
        assert query(body=b'{"limit":"sensitive"}') == 400
        assert query(path="get_memory") == 400
        assert query(body=b'{"memory_id":"sensitive OR 1=1"}', path="get_memory") == 400
        with pytest.raises(StorageError):
            Server(s.service, s.directory)
        with pytest.raises(APIError):
            EMSClient("http://external:1234", c._token)
        with pytest.raises(APIError):
            c.call("list_memories", limit=101)
        c.close()
        with pytest.raises(APIError, match="EMS_CLIENT_CLOSED"):
            c.health()


def test_rate_limit():
    with host(rpm=1) as (c, _, _, _):
        assert c.health()
        with pytest.raises(APIError, match="EMS_RATE_LIMIT_EXCEEDED"):
            c.health()


def test_reconnect_retry():
    with host() as (c, _, s, u):
        x = send(c)
        page = c.call("events")
        assert page["items"][0]["correlation_id"] == x["request_id"]
        assert next(c.subscribe()) == page["items"][0]
        assert c.call("events") == page
        send(c)
        assert len(c.call("events", cursor=page["next_cursor"])["items"]) == 1
        with pytest.raises(APIError, match="EMS_CURSOR_EXPIRED"):
            c.call("events", cursor=secrets.token_hex(16))
        # Actual listener interruption. Retry a read while the host rebinds.
        s.shutdown()
        s.server_close()
        with pytest.raises(APIError, match="EMS_SERVICE_UNAVAILABLE"):
            c.health()
        result = []
        client = EMSClient(u, c._token, retries=3, timeout=0.4)

        def poll():
            result.append(client.call("events", cursor=page["next_cursor"]))

        th = Thread(target=poll)
        th.start()
        time.sleep(0.025)
        with running(s.service, list(s.directory.entries), port=s.server_port):
            th.join(timeout=15)
            assert result and len(result[0]["items"]) == 1


def test_timeout():
    with (
        host() as (c, _, s, u),
        closing(sqlite3.connect(s.service.core.store._path)) as lock,
    ):
        lock.execute("BEGIN IMMEDIATE")
        with pytest.raises(APIError, match="EMS_REQUEST_TIMEOUT"):
            EMSClient(u, c._token, timeout=0.01).health()
        lock.rollback()
        assert c.health()


def issue_certificate(tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "local")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(minutes=5))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    chain = tmp_path / "tls.pem"
    private = tmp_path / "key.pem"
    chain.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return chain, private


def test_tls(tmp_path):
    chain, private = issue_certificate(tmp_path)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(chain, private)
    with (
        host() as (c, _, s, _),
        running(s.service, list(s.directory.entries), tls=ctx) as secure,
    ):
        u = f"https://127.0.0.1:{secure.server_port}"
        with EMSClient(u, c._token, ca_file=str(chain)) as client:
            assert client.ssl and client.ssl.minimum_version >= ssl.TLSVersion.TLSv1_2
            assert (
                client.ssl.check_hostname
                and client.ssl.verify_mode == ssl.CERT_REQUIRED
            )
            assert client.health()
        with pytest.raises(APIError, match="EMS_SERVICE_UNAVAILABLE"):
            EMSClient(u, c._token).health()


def test_cli(monkeypatch, capsys):
    with host(clock=lambda: datetime(2020, 1, 3, tzinfo=UTC)) as (c, _, s, u):
        monkeypatch.setenv("EMS_URL", u)
        monkeypatch.setenv("EMS_TOKEN", c._token)
        ids = [send(c)["data"]["memory_id"] for i in range(3)]
        ep = c.call("create_episode", ids=ids, tag="episode")["id"]
        cat = c.get_memory(ids[0])["observation_category"]
        pat = c.call(
            "detect_observation_patterns", category=cat, pattern_type="category"
        )["id"]
        for command in [
            "health",
            "version",
            "capabilities",
            "diagnostics",
            "config validate",
            "identity",
            "permissions",
            "memory list",
            "episode list",
            "pattern list",
            "context reconstruct",
            "episode get " + ep,
            "pattern inspect " + pat,
        ] + [
            x + " " + ids[0]
            for x in (
                "memory get",
                "memory provenance",
                "memory history",
                "association list",
                "context get",
            )
        ]:
            monkeypatch.setattr(sys, "argv", ["ems", "--json", *command.split()])
            assert main() == 0
            out = capsys.readouterr().out
            assert json.loads(out) and c._token not in out
        monkeypatch.setenv("EMS_TOKEN", secrets.token_hex(32))
        assert main() == 3
        monkeypatch.delenv("EMS_TOKEN")
        assert main() == 2

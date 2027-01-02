"""Installed SDK transport checks using temporary trust in child processes only."""

import os
import socket
import ssl
import subprocess
import tempfile
import time
from pathlib import Path

from eon_ems.public import EMSClient

from ems.api_tests.helpers import host, running
from ems.api_tests.test_boundary import issue_certificate


def main():
    folder = Path(Path("build/ems/consumer-location.txt").read_text())
    with tempfile.TemporaryDirectory() as private, host() as (c, _, server, _):
        chain, key = issue_certificate(Path(private))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(chain, key)
        with running(server.service, list(server.directory.entries), tls=ctx) as secure:
            url = f"https://127.0.0.1:{secure.server_port}"
            env = dict(os.environ, EMS_URL=url, EMS_TOKEN=c._token, EMS_TLS="1")
            for var in (
                "NODE_EXTRA_CA_CERTS",
                "NODE_TLS_REJECT_UNAUTHORIZED",
                "EMS_SHORT",
            ):
                env.pop(var, None)
            client = EMSClient(url, c._token, ca_file=str(chain))
            assert client.ssl and client.ssl.minimum_version >= ssl.TLSVersion.TLSv1_2
            with socket.create_connection(secure.server_address, timeout=2) as sock:
                time.sleep(0.35)
                with client.ssl.wrap_socket(
                    sock, server_hostname="127.0.0.1"
                ) as stream:
                    print("Delayed TLS handshake", stream.version())
            secure.admission.timeout = 0.35
            with socket.create_connection(secure.server_address, timeout=3) as sock:
                assert not sock.recv(1)
            secure.admission.timeout = 10
            assert secure.admission.metrics()["counters"]["admission_timeout"] >= 1
            assert client.health()["storage"] == "AVAILABLE"
            client.close()
            print("Stalled handshake expired and Python readiness recovered")
            code = """const {EMSClient}=require('@ovic-labs/eon-ems');
            new EMSClient({url:process.env.EMS_URL,token:process.env.EMS_TOKEN})
            .health().then(x=>console.log(x.storage)).catch(e=>console.log(e.code));"""
            for trust, expected in [
                (False, "EMS_SERVICE_UNAVAILABLE"),
                (True, "AVAILABLE"),
            ]:
                override = {"NODE_EXTRA_CA_CERTS": str(chain)} if trust else {}
                out = subprocess.check_output(
                    ["node", "-e", code],
                    env={**env, **override},
                    cwd=folder,
                    text=True,
                    timeout=20,
                )
                assert out.strip() == expected, out
            print(
                "Installed Node rejected untrusted chain and accepted process-scoped test trust"
            )
            native = subprocess.run(
                ["build/ems/consumer/consumer.exe", str(secure.server_port), "0" * 32],
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            assert (
                native.returncode == 1 and native.stderr == "EMS_SERVICE_UNAVAILABLE"
            ), native.stderr
            print("WinHTTP rejected untrusted test chain. No Windows trust changes.")


if __name__ == "__main__":
    main()

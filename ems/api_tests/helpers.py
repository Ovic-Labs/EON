import secrets
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

from eon_ems.intelligence import Config
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.public import EMSClient
from eon_ems.public.auth import ROLES, Directory, Principal
from eon_ems.public.server import Server
from eon_ems.public.service import Service
from eon_ems.storage import SQLiteStore

from ems.tests.test_ems import CTX


def principal(name, role, session=CTX["session_id"], expired=False):
    return Principal.issue(
        name,
        role,
        session,
        CTX["interaction_id"],
        int(time.time()) + (-1 if expired else 900),
        secrets.token_urlsafe(32),
        consent=True,
        delete=role == "OPERATOR",
        diagnostics=True,
        review=True,
    )


@contextmanager
def running(service, principals, rpm=6000, tls=None, port=0):
    with Server(
        service, Directory(principals, rpm), port, development=True, tls=tls
    ) as server:
        th = Thread(target=server.serve_forever, args=(0.03,))
        th.start()
        try:
            yield server
        finally:
            server.shutdown()
            th.join()


@contextmanager
def host(rpm=6000, ttl=600, clock=None):
    with tempfile.TemporaryDirectory() as tmp:
        db = SQLiteStore(
            Path(tmp) / "test",
            secrets.token_bytes(32),
            ttl=ttl,
            create=True,
            timeout_ms=3000,
            **({"clock": clock} if clock else {}),
        )
        app = Service(
            MemoryEngine(db, Policy(True)),
            Config(allow_uncertain=True, stages=("EXPERIMENTAL",)),
        )
        people = [principal(x, x) for x in ROLES] + [
            principal("foreign", "OPERATOR", "other"),
            principal("expired", "ERE", expired=True),
        ]
        try:
            with running(app, people, rpm) as server:
                url = f"http://127.0.0.1:{server.server_port}"
                clients = {p.identity: EMSClient(url, p.token) for p in people}
                yield clients["OPERATOR"], clients, server, url
        finally:
            db.close()

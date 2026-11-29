"""Independent workers observe withdrawal and reject stale deployment leases."""

import multiprocessing
from contextlib import ExitStack
from multiprocessing.connection import Connection
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from eon_ers.models.deployment import DeploymentLease, manifest_digest, permits_deployment
from eon_ers.models.manifest import ModelManifest


def _worker(conn: Connection, manifest: ModelManifest, digest: str):
    with conn:
        while (instant := conn.recv()) is not None:
            with patch("eon_ers.models.deployment.time.time", return_value=instant):
                conn.send(permits_deployment(manifest, digest))


def test_withdrawal_and_lease_expiry_across_two_running_workers(tmp_path, monkeypatch):
    manifest = ModelManifest.model_validate_json(
        Path("packages/ers/models/facial_emotion_model.json").read_bytes()
    )
    key = Ed25519PrivateKey.generate()
    path = tmp_path / "lease.json"
    monkeypatch.setenv("EON_ERS_FACIAL_LEASE", str(path))
    monkeypatch.setenv("EON_ERS_DEPLOYMENT_PUBLIC_KEY", key.public_key().public_bytes_raw().hex())
    digest = "9" * 64
    lease = DeploymentLease(
        manifest_sha256=manifest_digest(manifest),
        record_sha256=digest,
        issued_at=100,
        expires_at=160,
        signature="",
    )
    signed = lease.model_copy(update={"signature": key.sign(lease.signing_bytes()).hex()})
    path.write_text(signed.model_dump_json())
    ctx = multiprocessing.get_context("spawn")
    with ExitStack() as stack:
        connections = []
        for _ in range(2):
            parent, child = ctx.Pipe()
            process = ctx.Process(target=_worker, args=(child, manifest, digest))
            process.start()
            child.close()
            stack.callback(parent.close)
            stack.callback(process.join, 5)
            stack.callback(process.terminate)
            connections.append(parent)

        def verify(instant, expected):
            for conn in connections:
                conn.send(instant)
            for conn in connections:
                assert conn.poll(15)
                assert conn.recv() is expected

        verify(99, False)
        verify(100, True)
        verify(159, True)
        verify(160, False)
        path.unlink()
        verify(150, False)
        path.write_text(signed.model_copy(update={"expires_at": 155}).model_dump_json())
        verify(151, False)

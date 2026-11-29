"""Short-lived, signed authorization for exact ERS deployment artifacts."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict

from eon_ers.models.manifest import ModelManifest

MAX_LEASE_SECONDS = 60


class DeploymentLease(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    manifest_sha256: str
    record_sha256: str
    issued_at: int
    expires_at: int
    signature: str

    def signing_bytes(self) -> bytes:
        fields = self.model_dump(exclude={"signature"})
        return (
            b"eon-deployment-v1\x00"
            + json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()
        )


def manifest_digest(manifest: ModelManifest) -> str:
    data = json.dumps(manifest.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def permits_deployment(manifest: ModelManifest, record_digest: str) -> bool:
    """Consult the operator-mounted signed lease on every approval decision."""
    path = os.getenv(f"EON_ERS_{manifest.modality.value.upper()}_LEASE")
    key = os.getenv("EON_ERS_DEPLOYMENT_PUBLIC_KEY")
    if not path or not key:
        return False
    try:
        with Path(path).open("rb") as stream:
            payload = stream.read(4097)
        if len(payload) > 4096:
            return False
        lease = DeploymentLease.model_validate_json(payload)
        now = time.time()
        if not (
            lease.issued_at <= now < lease.expires_at
            and lease.expires_at - lease.issued_at <= MAX_LEASE_SECONDS
            and lease.record_sha256 == record_digest
            and lease.manifest_sha256 == manifest_digest(manifest)
        ):
            return False
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            bytes.fromhex(lease.signature), lease.signing_bytes()
        )
        return True
    except (OSError, ValueError, InvalidSignature):
        return False

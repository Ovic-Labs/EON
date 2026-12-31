"""Local encryption. The host supplies a random 32-byte master key outside the DB."""

import hmac
import json
import os
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def canonical(data: object) -> bytes:
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


class Vault:
    def __init__(self, key: bytes):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError
        keys = HKDF(
            algorithm=hashes.SHA256(), length=64, salt=None, info=b"eon-ems-sqlite-v1"
        ).derive(key)
        self.box = AESGCM(keys[:32])
        self._mac = keys[32:]
        self.id = self.token("key-check")

    def token(self, *data: object) -> str:
        return hmac.digest(self._mac, canonical(data), "sha256").hex()

    def seal(self, where: str, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self.box.encrypt(nonce, data, where.encode())

    def open(self, where: str, data: bytes) -> bytes:
        return self.box.decrypt(data[:12], data[12:], where.encode())

    def read(self, where: str, data: bytes) -> Any:
        return json.loads(self.open(where, data))

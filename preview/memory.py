"""Opt-in delivery of exact server-issued estimates. No media or disk queue."""

import os
import re
from collections import OrderedDict, deque
from hmac import compare_digest
from secrets import token_hex
from threading import Lock
from time import monotonic

from eon_ems.public import APIError, EMSClient, ERSConnector

from .contract import Problem


def configured(url, ca_file):
    token = os.environ["EMS_ERS_TOKEN"]
    pair = os.environ["ERS_EMS_PAIRING_KEY"]
    if not url.startswith("https://") or pair == token:
        raise ValueError("Invalid EMS configuration")
    client = EMSClient(url, token, timeout=1.5, retries=1, ca_file=ca_file)
    return MemoryBridge(client, pair)


class MemoryBridge:
    def __init__(self, client, pair):
        if not re.fullmatch("[a-zA-Z0-9_-]{32,128}", pair):
            raise ValueError("Invalid pairing key")
        if client.call("identity")["role"] != "ERS":
            raise ValueError("Expected ERS credential")
        health = client.call("health/ready")
        if health["storage"] != "AVAILABLE" or not health["allow_uncertain"]:
            raise ValueError("Scoped uncertain storage is disabled")
        self.scope = client.call("session")
        self.client = client
        self.pair = pair
        self.pending = OrderedDict()
        self.attempts = deque()
        self.sequence = 0
        self.lock = Lock()
        self.sender = Lock()

    def prune(self):
        with self.lock:
            while self.pending and next(iter(self.pending.values()))[0] <= monotonic():
                self.pending.popitem(last=False)

    def issue(self, raw):
        if len(raw) > 4194304:
            return None
        with self.lock:
            self.sequence += 1
            ticket = token_hex(32)
            self.pending[ticket] = (monotonic() + 60, self.sequence, raw)
            while (
                len(self.pending) > 16
                or sum(len(v[2]) for v in self.pending.values()) > 8388608
            ):
                self.pending.popitem(last=False)
            return ticket

    def save(self, pair, ticket, version):
        with self.lock:
            now = monotonic()
            while self.attempts and self.attempts[0] <= now - 10:
                self.attempts.popleft()
            if len(self.attempts) >= 12:
                raise Problem(429, "EMS_BUSY")
            self.attempts.append(now)
            if (
                not self.pair
                or not pair.isascii()
                or not compare_digest(pair, self.pair)
            ):
                raise Problem(403, "PAIRING_DENIED")
            item = self.pending.get(ticket)
            if not item or item[0] <= monotonic():
                raise Problem(410, "OBSERVATION_EXPIRED")
        if not self.sender.acquire(False):
            raise Problem(429, "EMS_BUSY")
        try:
            context = dict(
                schema_version="1.0.0",
                **self.scope,
                sequence=item[1],
                environment="APPLICATION",
                application_tag=None,
                related_event_ids=[],
            )
            data = ERSConnector(self.client).ingest(item[2], context, version)["data"]
            if data.get("status") not in (
                "MEMORY_CREATED_WITH_UNCERTAINTY",
                "MEMORY_ALREADY_EXISTS",
            ) or not data.get("memory_id"):
                raise Problem(422, "EMS_INELIGIBLE")
            return {"status": data["status"]}
        except APIError as exc:
            if exc.status in (401, 403):
                raise Problem(403, "EMS_DENIED") from None
            if exc.status in (400, 409, 422):
                raise Problem(422, "EMS_INELIGIBLE") from None
            raise Problem(503, "EMS_UNAVAILABLE") from None
        finally:
            self.sender.release()

    def close(self):
        with self.sender, self.lock:
            self.pair = None
            self.pending.clear()
            self.client.close()

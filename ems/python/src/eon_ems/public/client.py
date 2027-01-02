"""Public loopback SDK. No database driver or storage key required."""

import asyncio
import json
import re
import ssl
import time
from base64 import b64encode
from collections.abc import Callable, Iterator
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from types import TracebackType
from typing import Any, Self
from uuid import uuid4

from ..contracts import Context
from ..validation import EMSException, strict_json
from .contract import (
    ARGS,
    GET,
    MAX,
    PREFIX,
    VERSION,
    WRITES,
    Data,
    response_validator,
    valid,
)


class APIError(Exception):
    def __init__(self, code: str, request_id: str = "", status: int = 0):
        self.code, self.request_id, self.status = code, request_id, status
        super().__init__(code)


class EMSClient:
    def __init__(
        self,
        url: str,
        token: str,
        *,
        timeout: float = 10,
        retries: int = 0,
        ca_file: str | None = None,
    ):
        if not isinstance(url, str) or not isinstance(token, str):
            raise APIError("EMS_CONFIGURATION_ERROR")
        m = re.fullmatch(r"(https?)://127\.0\.0\.1:([1-9][0-9]{0,4})", url)
        if (
            not m
            or int(m[2]) > 65535
            or not re.fullmatch("[a-zA-Z0-9_-]{32,128}", token)
            or type(timeout) not in (int, float)
            or not 0 < timeout <= 60
            or type(retries) is not int
            or not 0 <= retries <= 3
            or (ca_file and m[1] != "https")
        ):
            raise APIError("EMS_CONFIGURATION_ERROR")
        self.port = int(m[2])
        self.ssl = (
            ssl.create_default_context(cafile=ca_file) if m[1] == "https" else None
        )
        if self.ssl is not None:
            self.ssl.minimum_version = max(
                self.ssl.minimum_version, ssl.TLSVersion.TLSv1_2
            )
        self._token = token
        self.timeout = timeout
        self.retries = retries

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        t: type[BaseException] | None,
        v: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._token = ""

    def request(self, op: str, **params: Any) -> Data:
        if not self._token:
            raise APIError("EMS_CLIENT_CLOSED")
        if op not in ARGS or not valid(op, params):
            raise APIError("EMS_INVALID_REQUEST")
        rid = uuid4().hex
        try:
            body = (
                None
                if op in GET
                else json.dumps(params, allow_nan=False, separators=(",", ":")).encode()
            )
        except (TypeError, ValueError, RecursionError):
            raise APIError("EMS_INVALID_REQUEST") from None
        if body and len(body) > (MAX if op == "create_memory" else 32768):
            raise APIError("EMS_REQUEST_TOO_LARGE")
        for attempt in range(self.retries + 1):
            try:
                return self._send(op, rid, body)
            except APIError as exc:
                if (
                    attempt == self.retries
                    or (op in WRITES and op != "create_memory")
                    or exc.code
                    not in (
                        "EMS_REQUEST_TIMEOUT",
                        "EMS_SERVICE_UNAVAILABLE",
                        "EMS_STORAGE_UNAVAILABLE",
                    )
                ):
                    raise
                time.sleep(0.05 * (2**attempt))
        raise APIError("EMS_INTERNAL_ERROR")

    def _send(self, op: str, rid: str, body: bytes | None) -> Data:
        c = (
            HTTPSConnection(
                "127.0.0.1", self.port, timeout=self.timeout, context=self.ssl
            )
            if self.ssl
            else HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        )
        try:
            c.request(
                "GET" if body is None else "POST",
                PREFIX + op,
                body,
                {
                    "Authorization": "Bearer " + self._token,
                    "X-Request-ID": rid,
                    "Content-Type": "application/json",
                    "X-EMS-Schema": VERSION,
                },
            )
            response = c.getresponse()
            raw = response.read(16777217)
            if len(raw) > 16777216:
                raise APIError("EMS_INVALID_RESPONSE", rid)
            obj = strict_json(raw)
            if (
                not valid("reply", obj)
                or obj["success"] != (response.status == 200)
                or (obj["success"] and obj["request_id"] != rid)
            ):
                raise APIError("EMS_INVALID_RESPONSE", rid)
            if not obj["success"]:
                raise APIError(obj["error"], obj["request_id"], response.status)
            if not response_validator(op).is_valid(obj["data"]):
                raise APIError("EMS_INVALID_RESPONSE", rid)
            return obj
        except TimeoutError:
            raise APIError("EMS_REQUEST_TIMEOUT", rid) from None
        except (OSError, HTTPException):
            raise APIError("EMS_SERVICE_UNAVAILABLE", rid) from None
        except (ValueError, EMSException, KeyError, TypeError, RecursionError):
            raise APIError("EMS_INVALID_RESPONSE", rid) from None
        finally:
            c.close()

    def call(self, op: str, **params: Any) -> Data:
        data: Data = self.request(op, **params)["data"]
        return data

    async def acall(self, op: str, **params: Any) -> Data:
        return await asyncio.to_thread(self.call, op, **params)

    def health(self) -> Data:
        return self.call("health")

    def get_memory(self, memory_id: str) -> Data:
        return self.call("get_memory", memory_id=memory_id)

    def memories(self, **filters: Any) -> Iterator[Data]:
        while True:
            page = self.call("list_memories", **filters)
            yield from page["memories"]
            if not page["next_cursor"]:
                return
            filters["cursor"] = page["next_cursor"]

    def subscribe(
        self, cursor: str | None = None, interval: float = 1
    ) -> Iterator[Data]:
        if not 0.05 <= interval <= 60:
            raise APIError("EMS_INVALID_REQUEST")
        while self._token:
            page = self.call("events", **({"cursor": cursor} if cursor else {}))
            yield from page["items"]
            cursor = page["next_cursor"]
            if not page["more"]:
                time.sleep(interval)


class ERSConnector:
    def __init__(self, client: EMSClient):
        self.client = client

    def ingest(
        self, read: bytes | Callable[[], bytes], context: Context, ers_version: str
    ) -> Data:
        try:
            raw = read() if callable(read) else read
        except (OSError, HTTPException):
            raise APIError("EMS_ERS_CONNECTION_ERROR") from None
        if type(raw) is not bytes or not 0 < len(raw) <= 4194304:
            raise APIError("EMS_EVENT_REJECTED")
        try:
            source = strict_json(raw)["id"]
        except (KeyError, EMSException, ValueError, RecursionError):
            raise APIError("EMS_EVENT_REJECTED") from None
        return self.client.request(
            "create_memory",
            source_event_id=source,
            protocol="preview-v1",
            response_b64=b64encode(raw).decode(),
            context=context,
            ers_version=ers_version,
        )

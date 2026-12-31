"""Versioned, transport-neutral endpoint. The host binds access out of band."""

from base64 import b64decode
from typing import Any

from ..validation import EMSException, strict_json
from .intake import Intake
from .ports import Access, Delivery, Repository, StorageError, require
from .vault import canonical


class StorageService:
    def __init__(self, store: Repository):
        self._store = store

    def handle(self, access: Access, request: bytes) -> bytes:
        try:
            require(type(request) is bytes and 0 < len(request) <= 6 * 1024**2)
            data = strict_json(request)
            require(data.pop("version", None) == "1")
            result = self._dispatch(access, data)
            return canonical({"version": "1", "result": result})
        except StorageError as exc:
            return canonical({"version": "1", "error": exc.code})
        except (
            EMSException,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            OverflowError,
        ):
            return canonical({"version": "1", "error": "INVALID_REQUEST"})

    def _dispatch(self, a: Access, d: dict[str, Any]) -> object:
        op = d.pop("op")
        if op == "ingest":
            require(
                set(d) == {"response_b64", "context", "ers_version"}
                and type(d["response_b64"]) is str
            )
            return Intake(self._store).ingest(
                a,
                Delivery(
                    b64decode(d["response_b64"], validate=True),
                    d["context"],
                    d["ers_version"],
                ),
            )
        if op == "list":
            require(set(d) == {"limit", "cursor", "start", "end"})
            return self._store.list_events(
                a, limit=d["limit"], cursor=d["cursor"], start=d["start"], end=d["end"]
            )
        require(set(d) == {"id"} and type(d["id"]) is str)
        if op == "get":
            return self._store.get_event(a, d["id"])
        if op == "delete":
            return self._store.request_deletion(a, d["id"])
        if op == "execute":
            return self._store.execute_deletion(a, d["id"])
        if op == "status":
            return self._store.deletion_status(a, d["id"])
        raise StorageError("INVALID_REQUEST")

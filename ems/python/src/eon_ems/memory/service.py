"""Small consumer protocol for a trusted host. No authentication decisions on the wire."""

from base64 import b64decode

from ..storage import Access, Delivery, StorageError
from ..storage.ports import require
from ..storage.retention import identifier
from ..storage.vault import canonical
from ..validation import EMSException, strict_json
from .engine import MemoryEngine
from .policy import Data


class MemoryService:
    def __init__(self, engine: MemoryEngine):
        self.engine = engine

    def handle(self, access: Access, request: bytes) -> bytes:
        try:
            require(type(request) is bytes and 0 < len(request) <= 6 * 1024**2)
            data = strict_json(request)
            require(data.pop("version", None) == "memory-1")
            result = self._dispatch(access, data)
        except (
            EMSException,
            StorageError,
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
            OverflowError,
        ):

            def reject() -> None:
                raise StorageError("INVALID_REQUEST")

            result = self.engine._run("invalid", reject)
        return canonical(dict(version="memory-1", **result))

    def _dispatch(self, a: Access, d: Data) -> Data:
        op = d.pop("op")
        if op == "process":
            require(
                set(d) == {"response_b64", "context", "ers_version"}
                and type(d["response_b64"]) is str
            )
            return self.engine.process_event(
                a,
                Delivery(
                    b64decode(d["response_b64"], validate=True),
                    d["context"],
                    d["ers_version"],
                ),
            )
        if op == "list":
            require(set(d) == {"filters"} and type(d["filters"]) is dict)
            return self.engine.list_memories(a, **d["filters"])
        key = identifier(d.pop("id"))
        if op == "update":
            require(set(d) == {"expected", "change"} and type(d["change"]) is dict)
            return self.engine.update_memory(a, key, d["expected"], **d["change"])
        require(not d)
        if op == "get":
            return self.engine.get_memory(a, key)
        if op == "episode":
            return self.engine.get_episode(a, key)
        if op == "history":
            return self.engine.get_memory_history(a, key)
        raise StorageError("INVALID_REQUEST")

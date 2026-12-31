"""Authorized Phase 1 projection followed by one durable transaction."""

from collections.abc import Callable
from datetime import datetime

from ..core import EMS, now, verify_source
from ..validation import defaults, strict_json
from .ports import (
    Access,
    Delivery,
    EventRepository,
    Prepared,
    Receipt,
    StorageError,
    require,
)


class Intake:
    def __init__(
        self, repository: EventRepository, clock: Callable[[], datetime] = now
    ):
        self.repo = repository
        self.clock = clock

    def ingest(self, a: Access, d: Delivery) -> Receipt:
        return self.batch(a, [d])[0]

    def batch(self, a: Access, deliveries: list[Delivery]) -> list[Receipt]:
        require(type(a) is Access, "EMS_PERMISSION_DENIED")
        a.check("write")
        require(type(deliveries) is list and 1 <= len(deliveries) <= 32)
        items = [self._prepare(a, d) for d in deliveries]
        return self.repo._commit(a, items)

    def _prepare(self, a: Access, d: Delivery) -> Prepared:
        require(
            type(d) is Delivery and type(d.ers_version) is str and bool(d.ers_version),
            "INVALID_PROVENANCE",
        )
        raw = b""

        def read() -> bytes:
            nonlocal raw
            raw = d.response() if callable(d.response) else d.response
            return raw

        cfg = defaults()
        cfg["allow_review"] = a.review is True
        # A fresh admission boundary has no pre-transaction claim on another delivery.
        result = EMS(cfg, clock=self.clock).ingest(
            read,
            d.context,
            grant=a.grant,
            ers_version=d.ers_version,
            session_start=d.session_start,
            session_end=d.session_end,
        )
        e = result["event"]
        err = result["error"]
        if e is None or e["disposition"] == "INVALID_INPUT":
            raise StorageError(err["code"] if err else "EMS_INVALID_EVENT")
        if (
            e["disposition"] not in ("OBSERVED", "UNCERTAIN")
            and a.diagnostics is not True
        ):
            raise StorageError(err["code"] if err else "DIAGNOSTICS_DISABLED")
        require(not e["context"]["related_event_ids"], "UNSUPPORTED_REFERENCE")
        verify_source(e, raw, a.grant)
        p = e["provenance"]
        wire = strict_json(raw)
        require(
            p["config_sha256"]
            and p["input_sha256"]
            and set(p["input_sha256"]) == set(wire["requested"]),
            "INVALID_PROVENANCE",
        )
        for o in e["observations"]:
            if o["category"] or o["scores"]:
                name = "vision" if o["modality"] == "video" else o["modality"]
                require(
                    all(
                        (
                            o["model_id"],
                            o["model_version"],
                            o["qualification"],
                            o["calibration"],
                            o["uncertainty"],
                            p["model_artifacts"].get(name),
                        )
                    ),
                    "INVALID_PROVENANCE",
                )
        candidate = result["candidate"]
        return Prepared(
            e,
            wire["estimate"]["timestamp"],
            candidate["memory_id"] if candidate else None,
        )

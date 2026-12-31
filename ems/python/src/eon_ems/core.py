"""Transient admission, authorization and bounded replay protection."""

from collections import OrderedDict
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
from threading import Lock
from typing import Callable
from uuid import uuid4

from .adapter import PreviewAdapter
from .contracts import (
    Candidate,
    Code,
    Config,
    Context,
    Disposition,
    Event,
    Health,
    Lifecycle,
    Result,
)
from .ports import Adapter, Audit, Grant, Integrity, Source
from .validation import EMSException, configuration, defaults, ensure, validate


def now() -> datetime:
    return datetime.now(UTC)


class Recent:
    def __init__(self, limit: int):
        self._limit = limit
        self._seen: OrderedDict[bytes, None] = OrderedDict()
        self._lock = Lock()

    def claim(self, source_id: str) -> bool:
        key = sha256(source_id.encode()).digest()
        with self._lock:
            if key in self._seen:
                return False
            self._seen[key] = None
            if len(self._seen) > self._limit:
                self._seen.popitem(last=False)
            return True


def reject(code: Code, event: Event | None = None) -> Result:
    return Result(
        schema_version="1.0.0",
        outcome="DUPLICATE" if code == "EMS_DUPLICATE_EVENT" else "REJECTED",
        event=event,
        candidate=None,
        error=EMSException(code).public(),
        transitions=["RECEIVED", "VALIDATING", "REJECTED"],
    )


REASONS: dict[Disposition, Code] = {
    "UNCERTAIN": "EMS_EVENT_ABSTAINED",
    "ABSTAINED": "EMS_EVENT_ABSTAINED",
    "MODEL_UNAVAILABLE": "EMS_MODEL_UNAVAILABLE",
    "MODALITY_UNAVAILABLE": "EMS_MODALITY_UNAVAILABLE",
    "INSUFFICIENT_EVIDENCE": "EMS_INSUFFICIENT_EVIDENCE",
    "PROCESSING_ERROR": "EMS_PROCESSING_ERROR",
    "INVALID_INPUT": "EMS_INVALID_EVENT",
}


class Gate:
    def __init__(self, allow_review: bool):
        self.allow_review = allow_review

    def prepare(self, event: Event) -> Result:
        state = event["disposition"]
        review = state == "UNCERTAIN"
        if state != "OBSERVED" and not (
            review
            and self.allow_review
            and event["status"] == "SUCCESS"
            and event["reported_category"]
        ):
            return reject(REASONS[state], event)
        candidate = Candidate(
            schema_version="1.0.0",
            memory_id=uuid4().hex,
            event_id=event["event_id"],
            category="REVIEW" if review else "OBSERVATION",
            lifecycle=Lifecycle(
                schema_version="1.0.0",
                state="ACCEPTED",
                changed_at=event["temporal"]["processed_at"],
            ),
        )
        return Result(
            schema_version="1.0.0",
            outcome="PREPARED",
            candidate=candidate,
            event=event,
            error=None,
            transitions=["RECEIVED", "VALIDATING", "ACCEPTED"],
        )


def authorized(context: Context, grant: Grant | None) -> bool:
    return (
        type(grant) is Grant
        and grant.authorized is True
        and grant.consent is True
        and (grant.session_id, grant.interaction_id)
        == (context["session_id"], context["interaction_id"])
    )


def verify_source(event: Event, original: bytes, grant: Grant) -> bool:
    """Verify caller-held original bytes without retaining them or claiming authenticity."""
    validate("Event", event)
    ensure(authorized(event["context"], grant), "EMS_PERMISSION_DENIED")
    ensure(
        type(original) is bytes
        and sha256(original).hexdigest() == event["provenance"]["source_sha256"],
        "EMS_INTEGRITY_ERROR",
    )
    return True


class EMS:
    def __init__(
        self,
        config: Config | bytes | None = None,
        *,
        clock: Callable[[], datetime] = now,
        adapter: Adapter | None = None,
        integrity: Integrity | None = None,
        audit: Audit | None = None,
    ):
        self._cfg = configuration(config if config is not None else defaults())
        self._clock = clock
        self._adapter: Adapter = adapter or PreviewAdapter(clock)
        self._recent: Integrity = integrity or Recent(self._cfg["duplicate_capacity"])
        self._gate = Gate(self._cfg["allow_review"])
        self._audit = audit

    def health(self) -> Health:
        return Health(
            schema_version="1.0.0",
            engine="EMS",
            version="0.1.0",
            ers_enabled=self._cfg["ers_enabled"],
            formation=True,
            review=self._cfg["allow_review"],
            storage=False,
            retrieval=False,
            deletion=False,
            encryption=False,
        )

    def ingest(
        self,
        source: bytes | Source,
        context: Context,
        *,
        grant: Grant | None = None,
        ers_version: str | None = None,
        session_start: datetime | None = None,
        session_end: datetime | None = None,
    ) -> Result:
        """Read an authorized preview-v1 response or invoke an authorized host reader."""
        try:
            ensure(self._cfg["ers_enabled"], "EMS_FEATURE_UNAVAILABLE")
            ctx = deepcopy(context)
            validate("Context", ctx)
            ensure(authorized(ctx, grant), "EMS_PERMISSION_DENIED")
            try:
                raw = source() if callable(source) else source
            except Exception:
                raise EMSException("EMS_ERS_CONNECTION_ERROR") from None
            ensure(
                type(raw) is bytes and 0 < len(raw) <= self._cfg["limit_bytes"],
                "EMS_INVALID_EVENT",
            )
            event = self._adapter.adapt(
                raw, ctx, self._clock(), ers_version, session_start, session_end
            )
            validate("Event", event)
            ensure(
                event["context"] == ctx
                and event["provenance"]["source_sha256"] == sha256(raw).hexdigest(),
                "EMS_INTEGRITY_ERROR",
            )
            if self._recent.claim(event["provenance"]["source_event_id"]):
                result = self._gate.prepare(event)
            else:
                result = reject("EMS_DUPLICATE_EVENT", event)
            validate("Result", result)
        except EMSException as exc:
            result = reject(exc.code)
        except Exception:
            result = reject("EMS_INTERNAL_ERROR")
        if self._audit:
            try:
                self._audit(
                    result["outcome"],
                    result["error"]["code"] if result["error"] else None,
                )
            except Exception:
                return reject("EMS_INTERNAL_ERROR")
        return result

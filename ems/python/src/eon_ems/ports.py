"""Host-owned capabilities. Phase 1 provides no durable operations."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from .contracts import (
    Category,
    Code,
    Context,
    Episode,
    Event,
    Modality,
    Outcome,
    Result,
)


@dataclass(frozen=True, slots=True)
class Grant:
    session_id: str
    interaction_id: str
    consent: bool
    authorized: bool


@dataclass(frozen=True, slots=True)
class Query:
    memory_id: str | None = None
    session_id: str | None = None
    interaction_id: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    context: Context | None = None
    event_ref: str | None = None
    category: Category | None = None


class Retrieval(Protocol):
    def lookup(self, query: Query, grant: Grant) -> tuple[Episode, ...]: ...


class Privacy(Protocol):
    def permits(self, ctx: Context, grant: Grant) -> bool: ...
    def expires_at(self, event: Event) -> datetime | None: ...
    def request_deletion(self, memory_id: str, grant: Grant) -> Result: ...


class Encryption(Protocol):
    def seal(self, content: bytes) -> bytes: ...
    def open(self, sealed: bytes) -> bytes: ...


class Audit(Protocol):
    def __call__(self, outcome: Outcome, reason: Code | None) -> None: ...


class Integrity(Protocol):
    def claim(self, source_id: str) -> bool: ...


class Association(Protocol):
    def context_for(self, session_id: str, interaction_id: str) -> Context: ...


class Formation(Protocol):
    def prepare(self, event: Event) -> Result: ...


class Adapter(Protocol):
    def adapt(
        self,
        payload: bytes,
        context: Context,
        received: datetime,
        version: str | None,
        session_start: datetime | None,
        session_end: datetime | None,
    ) -> Event: ...


class Source(Protocol):
    def __call__(self) -> bytes: ...


class ProvenanceResolver(Protocol):
    def original(self, event: Event, grant: Grant) -> bytes: ...


class EvidencePolicy(Protocol):
    def permits_modality(self, channel: Modality) -> bool: ...

"""Host-issued capabilities and persistence ports. Never deserialize a caller's access flags."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, TypedDict

from ..contracts import Context, Event, Provenance
from ..ports import Grant, Source


class StorageError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def require(condition: object, code: str = "INVALID_REQUEST") -> None:
    if not condition:
        raise StorageError(code)


@dataclass(frozen=True, slots=True)
class Access:
    grant: Grant
    read: bool = False
    write: bool = False
    delete: bool = False
    review: bool = False
    diagnostics: bool = False
    audit: bool = False

    def check(self, permission: str) -> None:
        g = self.grant
        require(
            type(g) is Grant
            and g.authorized is True
            and g.consent is True
            and getattr(self, permission, None) is True
            and all(
                type(x) is str and 0 < len(x) <= 128
                for x in (g.session_id, g.interaction_id)
            ),
            "EMS_PERMISSION_DENIED",
        )


@dataclass(frozen=True, slots=True)
class Delivery:
    response: bytes | Source
    context: Context
    ers_version: str
    session_start: datetime | None = None
    session_end: datetime | None = None


@dataclass(frozen=True, slots=True)
class Prepared:
    event: Event
    original_timestamp: str
    memory_id: str | None


class Receipt(TypedDict):
    status: str
    event_id: str
    memory_id: str | None
    disposition: str


class Page(TypedDict):
    events: list[Event]
    next_cursor: str | None


class EventRepository(Protocol):
    def _commit(self, a: Access, items: list[Prepared]) -> list[Receipt]: ...
    def get_event(self, a: Access, event_id: str) -> Event: ...
    def list_events(
        self,
        a: Access,
        *,
        limit: int = 25,
        cursor: str | None = None,
        start: str | None = None,
        end: str | None = None,
        engine: str = "ERS",
        state: str = "ACTIVE",
        time_field: str = "occurred",
    ) -> Page: ...


class MemoryRepository(Protocol):
    def get_memory(self, a: Access, memory_id: str) -> dict[str, Any]: ...


class EpisodeRepository(Protocol):
    def create_episode(self, a: Access, ids: list[str], tag: str) -> str: ...
    def get_episode(self, a: Access, episode_id: str) -> dict[str, Any]: ...
    def update_episode(self, a: Access, episode_id: str, tag: str) -> None: ...


class ContextRepository(Protocol):
    def get_context(self, a: Access, event_id: str) -> Context: ...


class ProvenanceRepository(Protocol):
    def get_provenance(self, a: Access, event_id: str) -> Provenance: ...


class LifecycleRepository(Protocol):
    def lifecycle(self, a: Access, event_id: str) -> list[dict[str, Any]]: ...


class RetentionRepository(Protocol):
    def request_deletion(self, a: Access, event_id: str) -> str: ...
    def execute_deletion(self, a: Access, request_id: str) -> str: ...
    def deletion_status(self, a: Access, request_id: str) -> str: ...
    def maintain(self) -> int: ...


class AuditRepository(Protocol):
    def audit(self, a: Access, limit: int = 25) -> list[dict[str, Any]]: ...


class Repository(
    EventRepository,
    MemoryRepository,
    EpisodeRepository,
    ContextRepository,
    ProvenanceRepository,
    LifecycleRepository,
    RetentionRepository,
    AuditRepository,
    Protocol,
):
    def health(self) -> str: ...

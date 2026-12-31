"""Host-provisioned, expiring, interaction-scoped service credentials."""

import re
from collections import deque
from dataclasses import dataclass, field
from hmac import compare_digest
from threading import Lock
from time import monotonic, time

from ..ports import Grant
from ..storage import Access
from ..storage.ports import require
from .contract import ARGS, DELETE, WRITES

BASE = {
    "health",
    "health/live",
    "health/ready",
    "version",
    "capabilities",
    "identity",
    "session",
}
ROLES = {
    "ERS": {"create_memory"},
    "ERE": {
        "rank_relevant_memories",
        "get_memory",
        "get_memory_associations",
        "provenance",
        "get_detected_patterns",
        "events",
    },
    "PSE": {"get_context"},
    "SIE": {
        "get_episode",
        "episode_timeline",
        "reconstruct_event_sequence",
        "associate_context",
        "events",
    },
    "ERG": {"get_context", "compare_memory_context", "get_contextual_associations"},
    "HBU": {
        "reconstruct_context",
        "get_memories_by_time_window",
        "get_pattern_evidence",
        "get_detected_patterns",
    },
    "READER": set(ARGS) - WRITES - {"diagnostics"},
    "OPERATOR": set(ARGS),
}


@dataclass(frozen=True)
class Principal:
    identity: str
    role: str
    access: Access
    expires: int
    token: str = field(repr=False)

    def __post_init__(self) -> None:
        require(
            self.role in ROLES
            and re.fullmatch("[A-Za-z0-9_-]{1,64}", self.identity)
            and type(self.expires) is int
            and re.fullmatch("[A-Za-z0-9_-]{32,128}", self.token),
            "INVALID_CONFIG",
        )
        self.access.check("read")
        for v in self.scope:
            require(re.fullmatch("[A-Za-z0-9_-]{1,64}", v), "INVALID_CONFIG")

    @property
    def scope(self) -> tuple[str, str]:
        return self.access.grant.session_id, self.access.grant.interaction_id

    def permissions(self) -> list[str]:
        ops = BASE | ROLES[self.role]
        if self.access.write is not True:
            ops = ops - (WRITES - DELETE)
        if self.access.delete is not True:
            ops = ops - DELETE
        return sorted(ops)

    @classmethod
    def issue(
        cls,
        identity: str,
        role: str,
        session: str,
        interaction: str,
        expires: int,
        token: str,
        *,
        consent: bool,
        review: bool = False,
        delete: bool = False,
        diagnostics: bool = False,
    ) -> "Principal":
        require(
            all(type(x) is bool for x in (review, delete, diagnostics, consent)),
            "INVALID_CONFIG",
        )
        grant = Grant(session, interaction, consent, True)
        return cls(
            identity,
            role,
            Access(
                grant,
                read=True,
                write=role in ("OPERATOR", "ERS", "SIE"),
                review=review,
                diagnostics=diagnostics,
                delete=delete,
            ),
            expires,
            token,
        )


class Directory:
    def __init__(self, principals: list[Principal], rpm: int = 300):
        require(type(rpm) is int and 1 <= rpm <= 60000, "INVALID_CONFIG")
        self.rpm = rpm
        self.lock = Lock()
        self.hits: dict[str, deque[float]] = {}
        self.replace(principals)

    def replace(self, principals: list[Principal]) -> None:
        require(
            1 <= len(principals) <= 128
            and len({p.token for p in principals}) == len(principals)
            and len({p.identity for p in principals}) == len(principals),
            "INVALID_CONFIG",
        )
        with self.lock:
            self.entries = tuple(principals)
            self.hits = {
                p.identity: self.hits.get(p.identity, deque()) for p in self.entries
            }

    def revoke_all(self) -> None:
        with self.lock:
            self.entries = ()

    def authenticate(self, header: str, *, charge: bool = True) -> Principal:
        require(header.isascii() and len(header) <= 135, "EMS_AUTHENTICATION_FAILED")
        with self.lock:
            found = None
            for entry in self.entries:
                if compare_digest(header, "Bearer " + entry.token):
                    found = entry
            if not found or found.expires <= time():
                from ..storage import StorageError

                raise StorageError("EMS_AUTHENTICATION_FAILED")
            if not charge:
                return found
            now = monotonic()
            q = self.hits[found.identity]
            while q and now - q[0] >= 60:
                q.popleft()
            require(len(q) < self.rpm, "EMS_RATE_LIMIT_EXCEEDED")
            q.append(now)
            return found

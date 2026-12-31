"""Policy transitions only. No method here writes, expires or deletes data."""

from .contracts import State

_EDGES: dict[State, tuple[State, ...]] = {
    "RECEIVED": ("VALIDATING",),
    "VALIDATING": ("ACCEPTED", "REJECTED"),
    "ACCEPTED": ("PENDING_STORAGE",),
    "PENDING_STORAGE": ("ACTIVE",),
    "ACTIVE": ("EXPIRED", "DELETED"),
    "EXPIRED": ("DELETED",),
    "REJECTED": (),
    "DELETED": (),
}


def permits(before: State, after: State) -> bool:
    return after in _EDGES[before]

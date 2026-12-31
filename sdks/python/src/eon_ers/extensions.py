"""Explicit in-process adapters for trusted application code only."""

from typing import Any, Protocol

from .batch import Job
from .errors import InternalError, InvalidInputError, UnsupportedOperationError
from .media.common import check, identifier
from .multimodal import Estimate, Sample
from .wire import validate


class Extension(Protocol):
    name: str
    version: str
    capability: str

    def transform(self, payload: dict[str, Any]) -> object: ...


def apply(adapter: Extension, source: Estimate | dict[str, Any]) -> Job | str:
    """Dispatch a trusted provider or exporter. Never import from configuration."""
    identifier(adapter.name)
    if adapter.version != "1.0.0" or adapter.capability not in ("provide", "export"):
        raise UnsupportedOperationError("Unsupported extension capability or version")
    export = adapter.capability == "export"
    if export:
        if not isinstance(source, Estimate):
            raise InvalidInputError("Expected an estimate")
        payload = source.as_dict()
        validate("estimate", payload)
    else:
        if not isinstance(source, dict):
            raise InvalidInputError("Expected a request")
        check(set(source) == {"request_id"})
        payload = {"request_id": identifier(source["request_id"])}
    try:
        value = adapter.transform(payload)
    except Exception:
        raise InternalError("Extension failed") from None
    if export:
        if isinstance(value, str) and len(value) <= 1048576:
            return value
    elif isinstance(value, Job) and value.request_id == source_id(source):
        items = [x for x in (value.audio, value.video, value.image) if x is not None]
        if items and all(isinstance(x, Sample) for x in items):
            return value
    raise InvalidInputError("Invalid extension output")


def source_id(source: Estimate | dict[str, Any]) -> str:
    if not isinstance(source, dict):
        raise InvalidInputError("Expected a request")
    return identifier(source["request_id"])

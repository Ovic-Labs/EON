"""Bounded JSON reading and offline contract validation."""

import json
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any

from .errors import InvalidInputError, UnsupportedOperationError


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError
    return out


def parse(raw: str | bytes) -> dict[str, Any]:
    try:
        if len(raw) > 8_388_608:
            raise ValueError
        obj = json.loads(raw, object_pairs_hook=unique)
        if type(obj) is not dict:
            raise ValueError
        json.dumps(obj, allow_nan=False)
        return obj
    except (RecursionError, ValueError, TypeError):
        raise InvalidInputError("Invalid JSON document") from None


def read(path: Path) -> dict[str, Any]:
    try:
        if not path.is_file() or path.is_symlink():
            raise ValueError
        with path.open("rb") as src:
            raw = src.read(65537)
        if len(raw) > 65536:
            raise ValueError
        return parse(raw)
    except (OSError, ValueError):
        raise InvalidInputError("Check regular JSON file (64 KiB limit)") from None


@lru_cache(maxsize=16)
def validator(name: str) -> Any:
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        raise UnsupportedOperationError(
            "Install the media extra for validation"
        ) from None
    docs = json.loads(
        files("eon_ers").joinpath("sdk_contracts.json").read_text(encoding="utf8")
    )
    if name not in docs:
        raise InvalidInputError("Unknown contract")
    return Draft202012Validator(
        docs[name], format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def validate(name: str, obj: dict[str, Any]) -> None:
    if not validator(name).is_valid(obj):
        raise InvalidInputError("Contract validation failed")


def dumps(name: str, obj: dict[str, Any]) -> str:
    """Validate before deterministic compact JSON export."""
    try:
        text = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(text) > 8388608:
            raise ValueError
    except (ValueError, TypeError, RecursionError):
        raise InvalidInputError("Invalid JSON value or size") from None
    validate(name, obj)
    return text


def loads(name: str, text: str | bytes) -> dict[str, Any]:
    value = parse(text)
    validate(name, value)
    return value

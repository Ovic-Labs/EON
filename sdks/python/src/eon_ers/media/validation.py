import json
from datetime import datetime
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator

from ..errors import InvalidInputError
from .common import Report, check


@lru_cache(maxsize=8)
def validator(kind: str) -> Any:
    definitions = json.loads(
        files(__package__).joinpath("contracts.json").read_text(encoding="utf8")
    )
    return Draft202012Validator(definitions[kind])


def canonical(value: object) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        raise InvalidInputError("Expected finite JSON") from None


def validate(kind: str, document: Report) -> None:
    canonical(document)
    check(validator(kind).is_valid(document), "Invalid " + kind + " document")
    for key in ("created_at", "updated_at", "annotated_at"):
        if key in document:
            try:
                stamp = datetime.fromisoformat(document[key])
                check("T" in document[key] and stamp.tzinfo is not None)
            except ValueError:
                raise InvalidInputError("Invalid timestamp") from None

"""Wire validation and redacted failures shared by EMS entry points."""

import json
import math
import re
from datetime import UTC, datetime
from functools import lru_cache
from importlib.resources import files
from typing import Any, cast

from jsonschema import Draft202012Validator

from .contracts import Code, Config, Error

SCHEMA = json.loads(files(__package__).joinpath("contracts.json").read_bytes())


class EMSException(Exception):
    def __init__(self, code: Code):
        self.code = code
        super().__init__(code)

    def public(self) -> Error:
        return Error(
            schema_version="1.0.0",
            code=self.code,
            message=self.code[4:].replace("_", " ").capitalize() + ".",
        )


def ensure(valid: bool, code: Code = "EMS_VALIDATION_ERROR") -> None:
    if not valid:
        raise EMSException(code)


def strict_json(data: bytes) -> dict[str, Any]:
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result = dict(items)
        ensure(len(result) == len(items))
        return result

    def number(s: str) -> float:
        f = float(s)
        ensure(math.isfinite(f))
        return f

    obj = json.loads(
        data.decode("utf8"),
        object_pairs_hook=pairs,
        parse_constant=number,
        parse_float=number,
    )
    ensure(isinstance(obj, dict))
    return cast(dict[str, Any], obj)


def utc(dt: datetime) -> str:
    ensure(isinstance(dt, datetime) and dt.utcoffset() is not None)
    return dt.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def instant(value: str) -> datetime:
    ensure(
        type(value) is str
        and bool(
            re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
                value,
            )
        )
    )
    try:
        dt = datetime.fromisoformat(value)
        ensure(dt.utcoffset() is not None)
        return dt.astimezone(UTC)
    except (ValueError, OverflowError):
        raise EMSException("EMS_INVALID_EVENT") from None


@lru_cache(maxsize=32)
def _validator(name: str) -> Draft202012Validator:
    ensure(name in SCHEMA["$defs"])
    return Draft202012Validator(
        {"$ref": "#/$defs/" + name, "$defs": SCHEMA["$defs"]},
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def validate(name: str, obj: object) -> None:
    """Check an EMS wire record. Never relay a third-party validator's input dump."""
    try:
        if isinstance(obj, dict) and "schema_version" in obj:
            ensure(obj["schema_version"] == "1.0.0", "EMS_SCHEMA_VERSION_UNSUPPORTED")
        json.dumps(obj, allow_nan=False)

        # Python regex '$' can match before a final newline. Reject control characters uniformly.
        def check_text(value: object) -> None:
            if isinstance(value, str):
                ensure(value.isprintable())
            elif isinstance(value, dict):
                for k, v in value.items():
                    check_text(k)
                    check_text(v)
            elif isinstance(value, list):
                for v in value:
                    check_text(v)

        check_text(obj)
        ensure(_validator(name).is_valid(obj))
        if name == "Temporal" and isinstance(obj, dict):
            occurrence = instant(obj["occurred_at"])
            ensure(
                occurrence
                <= instant(obj["ingested_at"])
                <= instant(obj["processed_at"])
            )
            if obj["session_start"]:
                ensure(instant(obj["session_start"]) <= occurrence)
            if obj["session_end"]:
                ensure(occurrence <= instant(obj["session_end"]))
        if name in ("Event", "Episode") and isinstance(obj, dict):
            validate("Temporal", obj["temporal"])
        if name == "Lifecycle" and isinstance(obj, dict):
            instant(obj["changed_at"])
        if name in ("Candidate", "Episode") and isinstance(obj, dict):
            validate("Lifecycle", obj["lifecycle"])
        if name == "Result" and isinstance(obj, dict):
            if obj["event"]:
                validate("Event", obj["event"])
            if obj["candidate"]:
                validate("Candidate", obj["candidate"])
                ensure(obj["event"]["event_id"] == obj["candidate"]["event_id"])
                ensure(obj["candidate"]["lifecycle"]["state"] == "ACCEPTED")
            ensure(
                obj["transitions"]
                == [
                    "RECEIVED",
                    "VALIDATING",
                    "ACCEPTED" if obj["outcome"] == "PREPARED" else "REJECTED",
                ]
            )
    except EMSException:
        raise
    except Exception:
        raise EMSException("EMS_VALIDATION_ERROR") from None


def defaults() -> Config:
    return Config(
        schema_version="1.0.0",
        engine="EMS",
        version="0.1.0",
        environment="development",
        log_level="WARNING",
        ers_enabled=True,
        ers_schema="1",
        allow_review=False,
        raw_media=False,
        persistent_storage=False,
        retention_seconds=0,
        duplicate_capacity=1024,
        limit_bytes=4194304,
    )


def configuration(value: object) -> Config:
    try:
        if type(value) is bytes:
            value = strict_json(value)
        validate("Config", value)
        ensure(isinstance(value, dict))
        c = cast(Config, value)
        ensure(
            type(c["limit_bytes"]) is int
            and type(c["duplicate_capacity"]) is int
            and type(c["retention_seconds"]) is int
        )
        return c.copy()
    except Exception:
        raise EMSException("EMS_CONFIGURATION_ERROR") from None

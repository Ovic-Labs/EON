"""The service and generators share these closed argument definitions."""

from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from ..validation import SCHEMA

Data = dict[str, Any]
PREFIX = "/api/v1/ems/"
VERSION = "1.0.0"
MAX = 6 * 1024**2
GET = {
    "health",
    "health/live",
    "health/ready",
    "version",
    "capabilities",
    "identity",
    "session",
    "ranking_config",
    "diagnostics",
}
PAGE = " limit after"
FILTER = " session_id interaction_id episode_id start end category modality authorized_context active_only"
RANK = " at criteria query_category association_id pattern_id"
DEF = "!pattern_type category sequence minimum window start end authorized_context"
PAIR = "!source !target"
MEM = "!memory_id"
EP = "!episode_id"
ARGS = {
    **dict.fromkeys(GET, ""),
    "create_memory": "!response_b64 !context !ers_version !protocol !source_event_id",
    "get_memory": MEM,
    "list_memories": "session_id interaction_id category modality episode_id context_id source_event_id start end cursor limit status",
    "update_memory": MEM + " !expected tag memory_status kind target unlink",
    "memory_history": MEM + PAGE,
    "provenance": MEM,
    "request_deletion": MEM,
    "deletion_status": "!deletion_id",
    "execute_deletion": "!deletion_id",
    "create_episode": "!ids !tag",
    "get_episode": EP,
    "list_episodes": "limit cursor",
    "episode_memories": EP + " limit cursor",
    "episode_timeline": EP + PAGE,
    "update_episode": EP + " !expected !ids tag",
    "episode_history": EP,
    "associate_context": MEM + " !expected !level !tag",
    "get_context": MEM,
    "compare_memory_context": PAIR,
    "calculate_context_relevance": MEM + " !criteria",
    "compare_memory_timestamps": PAIR,
    "get_temporal_relationship": PAIR,
    "get_memories_by_time_window": "window at"
    + PAGE
    + FILTER.replace(" start end", ""),
    "find_association_candidates": "!source"
    + PAGE
    + FILTER.replace(" active_only", ""),
    "create_memory_association": PAIR,
    "get_memory_associations": MEM + PAGE,
    "update_association_status": "!association_id !expected !status",
    "detect_observation_patterns": DEF,
    "analyze_temporal_patterns": DEF,
    "get_detected_patterns": PAGE,
    "get_pattern_evidence": "!pattern_id",
    "recalculate_pattern": "!pattern_id",
    "rank_relevant_memories": "memory_id offset limit" + RANK + FILTER,
    "explain_memory_ranking": MEM + RANK + FILTER,
    "calculate_memory_relevance": MEM + RANK,
    "evaluate_memory_decay": MEM + " at",
    "detect_memory_conflicts": PAIR + " expected",
    "get_memory_conflicts": MEM + PAGE,
    "resolve_memory_conflict": "!conflict_id !expected !status reference",
    "find_consolidation_candidates": "!memory_ids",
    "get_consolidation_history": MEM + PAGE,
    "history": "!kind !item_id" + PAGE,
    "events": "cursor limit",
}
ARGS["get_contextual_associations"] = ARGS["find_association_candidates"]
ARGS["reconstruct_event_sequence"] = ARGS["reconstruct_context"] = (
    "around source_event_id window" + PAGE + FILTER
)
NOTIFY = {
    "create_memory": "memory.created",
    "update_memory": "memory.updated",
    "associate_context": "context.updated",
    "create_episode": "episode.created",
    "update_episode": "episode.updated",
    "create_memory_association": "association.created",
    "update_association_status": "association.updated",
    "detect_observation_patterns": "pattern.detected",
    "analyze_temporal_patterns": "pattern.detected",
    "recalculate_pattern": "pattern.detected",
    "detect_memory_conflicts": "conflict.detected",
    "resolve_memory_conflict": "conflict.updated",
    "find_consolidation_candidates": "consolidation.created",
    "execute_deletion": "memory.deleted",
}
DELETE = {"execute_deletion", "deletion_status", "request_deletion"}
WRITES = set(NOTIFY) | DELETE
ID = {"type": "string", "pattern": "^[a-f0-9]{32}$", "maxLength": 32}
TEXT = {"type": "string", "minLength": 1, "maxLength": 128}
TIME = {"type": "string", "pattern": "^[0-9]{4}-.+Z$"}


def closed(fields: Data, required: list[str] | None = None) -> Data:
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields) if required is None else required,
        "additionalProperties": False,
    }


def field(name: str, op: str) -> Data:
    if name == "cursor" and op in ("list_episodes", "events"):
        return ID
    if name == "context":
        return {"$ref": "#/$defs/Context"}
    if name == "protocol":
        return {"const": "preview-v1"}
    if name == "response_b64":
        return {
            "type": "string",
            "minLength": 1,
            "maxLength": 5592408,
            "contentEncoding": "base64",
        }
    if name in ("limit", "expected", "after", "minimum", "offset") and not (
        name == "after" and op not in ("memory_history", "history")
    ):
        return {
            "type": "integer",
            "minimum": 0 if name in ("after", "offset") else 1,
            "maximum": 100 if name == "limit" else 2147483647,
        }
    if name in ("ids", "memory_ids", "sequence"):
        return {
            "type": "array",
            "items": TEXT if name == "sequence" else ID,
            "minItems": 0 if op == "update_episode" else 1,
            "maxItems": 100,
        }
    if name in ("criteria", "authorized_context"):
        return {
            "type": "object",
            "minProperties": 1,
            "maxProperties": 7,
            "additionalProperties": TEXT,
        }
    if name == "active_only":
        return {"type": "boolean"}
    if name in ("source", "target", "around", "unlink", "reference") or (
        name.endswith("_id") and name not in ("session_id", "interaction_id")
    ):
        return ID
    return TEXT


def request(op: str) -> Data:
    keys = ARGS[op].split()
    return closed(
        {k.lstrip("!"): field(k.lstrip("!"), op) for k in keys},
        [k[1:] for k in keys if k.startswith("!")],
    )


EVENT = closed(
    dict(
        event_id=ID,
        event_type={"enum": ["ems." + v for v in sorted(set(NOTIFY.values()))]},
        schema_version={"const": VERSION},
        timestamp=TIME,
        source_engine={"const": "EMS"},
        identity=TEXT,
        correlation_id=ID,
        memory_ids={"type": "array", "items": ID},
        reference=ID,
    )
)
ERROR = {"type": "string", "pattern": "^EMS_[A-Z0-9_]+$"}
REPLY = closed(
    dict(
        schema_version={"const": VERSION},
        status=TEXT,
        success={"type": "boolean"},
        data={"type": ["object", "null"]},
        error={"anyOf": [{"type": "null"}, ERROR]},
        request_id=ID,
        timestamp=TIME,
        elapsed_ms={"type": "number", "minimum": 0},
    )
)
REPLY["oneOf"] = [
    {
        "properties": {
            "success": {"const": True},
            "data": {"type": "object"},
            "error": {"type": "null"},
        }
    },
    {
        "properties": {
            "success": {"const": False},
            "data": {"type": "null"},
            "error": ERROR,
        }
    },
]
DEFS = SCHEMA["$defs"]


@lru_cache(maxsize=80)
def validator(op: str) -> Draft202012Validator:
    schema = {"reply": REPLY, "event": EVENT}.get(op)
    return Draft202012Validator({"$defs": DEFS, **(schema if schema else request(op))})


def payload(op: str) -> Data:
    fields: Data = {}
    if op == "get_memory":
        fields = dict(
            memory_id=ID,
            source_event_id=ID,
            evidence={"$ref": "#/$defs/Event"},
            version={"type": "integer"},
        )
    elif op == "list_memories" or op == "episode_memories":
        fields = dict(
            memories={"type": "array", "items": {"type": "object"}},
            next_cursor={"type": ["string", "null"]},
        )
    elif op == "events":
        fields = dict(
            items={"type": "array", "items": EVENT},
            next_cursor={"type": ["string", "null"]},
            more={"type": "boolean"},
            delivery={"const": "BEST_EFFORT"},
        )
    elif op == "create_memory":
        fields = dict(status=TEXT, decision=TEXT, storage=TEXT)
    elif op in ("health", "health/ready"):
        fields = dict(storage={"const": "AVAILABLE"})
    elif op in ("get_episode", "create_episode", "update_episode"):
        fields = dict(id=ID, memory_ids={"type": "array", "items": ID})
    elif op == "rank_relevant_memories":
        fields = dict(items={"type": "array"}, total={"type": "integer"})
    elif op in (
        "reconstruct_context",
        "reconstruct_event_sequence",
        "episode_timeline",
        "get_memories_by_time_window",
    ):
        fields = dict(records={"type": "array"}, reconstruction_id=ID)
    elif op == "version":
        fields = dict(
            engine=TEXT, api={"const": "v1"}, schema={"const": VERSION}, event=TEXT
        )
    elif op == "health/live":
        fields = dict(live={"const": True})
    elif op == "diagnostics":
        fields = dict(storage={"const": "AVAILABLE"}, core={"type": "object"})
    elif op == "session":
        fields = dict(session_id=TEXT, interaction_id=TEXT)
    elif op in ("identity", "capabilities"):
        fields = dict(operations={"type": "array", "items": {"enum": sorted(ARGS)}})
    elif op in ("associate_context", "update_memory"):
        fields = dict(memory_id=ID, version={"type": "integer"})
    elif op == "get_context":
        fields = dict(original={"$ref": "#/$defs/Context"}, version={"type": "integer"})
    elif op == "provenance":
        return {"$ref": "#/$defs/Provenance"}
    elif op in DELETE:
        fields = dict(deletion_id=ID, status=TEXT)
    elif op in ("compare_memory_context", "calculate_context_relevance"):
        fields = dict(
            score={"type": ["number", "null"]},
            matched={"type": "array"},
            incomplete={"type": "boolean"},
        )
    elif op in ("get_temporal_relationship", "compare_memory_timestamps"):
        fields = dict(relationship=TEXT, ordering_uncertain={"type": "boolean"})
    elif op in (
        "create_memory_association",
        "update_association_status",
        "resolve_memory_conflict",
    ):
        fields = dict(
            id=ID, version={"type": "integer"}, status=TEXT, evidence={"type": "array"}
        )
    elif op in (
        "analyze_temporal_patterns",
        "detect_observation_patterns",
        "recalculate_pattern",
        "get_pattern_evidence",
    ):
        fields = dict(
            qualification=TEXT,
            observation_count={"type": "integer"},
            evidence={"type": "array"},
        )
    elif op in ("calculate_memory_relevance", "explain_memory_ranking"):
        fields = dict(
            memory_id=ID,
            score={"type": ["number", "null"]},
            position={"type": "integer"},
            contributions={"type": "object"},
        )
    elif op == "ranking_config":
        fields = dict(policy={"type": "object"}, algorithm_version=TEXT)
    elif op == "evaluate_memory_decay":
        fields = dict(factor={"type": ["number", "null"]}, algorithm_version=TEXT)
    else:
        fields = dict(items={"type": "array", "items": {"type": "object"}})
    return {"type": "object", "required": list(fields), "properties": fields}


@lru_cache(maxsize=64)
def response_validator(op: str) -> Draft202012Validator:
    return Draft202012Validator({"$defs": DEFS, **payload(op)})


def valid(op: str, data: Data) -> bool:
    return bool(validator(op).is_valid(data))

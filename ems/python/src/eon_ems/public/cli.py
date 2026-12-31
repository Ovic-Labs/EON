"""Read-only CLI and explicit service launcher."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from ..validation import EMSException, strict_json
from .client import APIError, EMSClient

COMMANDS = {
    "health": "health",
    "version": "version",
    "capabilities": "capabilities",
    "identity": "identity",
    "diagnostics": "diagnostics",
    "config validate": "validate",
    "permissions": "identity",
    "memory get": "get_memory",
    "memory list": "list_memories",
    "memory history": "memory_history",
    "memory provenance": "provenance",
    "episode get": "get_episode",
    "episode list": "list_episodes",
    "context get": "get_context",
    "context reconstruct": "reconstruct_context",
    "association list": "get_memory_associations",
    "pattern list": "get_detected_patterns",
    "pattern inspect": "get_pattern_evidence",
}


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="ems",
        description="EMS loopback client. Use EMS_URL and EMS_TOKEN. Add --json before the command.",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--config", type=Path, help="Optional non-secret JSON client settings"
    )
    groups = parser.add_subparsers(required=True)
    servers = groups.add_parser("serve", help="Run using a host configuration file")
    servers.add_argument("file", type=Path)
    servers.set_defaults(operation="serve")
    nested: dict[str, Any] = {}
    for label, op in COMMANDS.items():
        parts = label.split()
        if len(parts) == 2:
            if parts[0] not in nested:
                nested[parts[0]] = groups.add_parser(parts[0]).add_subparsers(
                    required=True
                )
            sub = nested[parts[0]].add_parser(parts[1])
        else:
            sub = groups.add_parser(label)
        sub.set_defaults(operation=op)
        if op in (
            "get_memory",
            "get_memory_associations",
            "memory_history",
            "provenance",
            "get_context",
        ):
            sub.add_argument("memory_id")
        if op == "get_episode":
            sub.add_argument("episode_id")
        if op == "get_pattern_evidence":
            sub.add_argument("pattern_id")
        if label.endswith("list") or op in ("reconstruct_context", "memory_history"):
            sub.add_argument("--limit", type=int, default=25)
        if op in ("list_memories", "list_episodes"):
            sub.add_argument("--cursor")
        if op in (
            "reconstruct_context",
            "get_memory_associations",
            "get_detected_patterns",
        ):
            sub.add_argument("--after")
        if op == "memory_history":
            sub.add_argument("--after", type=int)
    args = vars(parser.parse_args())
    compact = args.pop("json")
    path = args.pop("config")
    op = args.pop("operation")
    try:
        if op == "serve":
            from .launcher import launch

            return launch(args["file"])
        cfg = strict_json(path.read_bytes()) if path else {}
        if set(cfg) - {"url", "timeout", "retries", "ca_file"}:
            raise ValueError
        url = os.getenv("EMS_URL", cfg.pop("url", "https://127.0.0.1:8785"))
        with EMSClient(url, os.environ["EMS_TOKEN"], **cfg) as c:
            data = (
                {"valid": True}
                if op == "validate"
                else c.call(op, **{k: v for k, v in args.items() if v is not None})
            )
        print(json.dumps(data, ensure_ascii=True, indent=None if compact else 2))
        return 0
    except APIError as exc:
        print(
            json.dumps(dict(error=exc.code, request_id=exc.request_id)), file=sys.stderr
        )
        return 3 if exc.status in (401, 403) else 1
    except (ValueError, KeyError, OSError, EMSException, TypeError, ImportError):
        print('{"error":"EMS_CONFIGURATION_ERROR"}', file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

"""Replay the checked-in public engineering case for cross-language tests."""

import json
from pathlib import Path

from eon_ems import EMS, Context, Grant

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    source = json.loads((ROOT / "tests/fixtures/ers-response.json").read_bytes())[
        "body"
    ]
    ctx = Context(
        schema_version="1.0.0",
        session_id="regression",
        interaction_id="shared",
        sequence=1,
        environment="APPLICATION",
        related_event_ids=[],
        application_tag=None,
    )
    result = EMS().ingest(
        json.dumps(source).encode(),
        ctx,
        grant=Grant("regression", "shared", True, True),
    )
    assert (
        result["outcome"] == "REJECTED"
        and result["event"]
        and result["event"]["conflict"] == "SIGNIFICANT_DISAGREEMENT"
    )
    path = ROOT / "build/ems/replay.json"
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(result), encoding="utf8")


if __name__ == "__main__":
    main()

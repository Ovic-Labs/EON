"""Contract replay against real HTTP, role checks and encrypted disk storage."""

import secrets
from uuid import uuid4

import pytest
from eon_ems.public import EMSClient
from eon_ems.storage import StorageError

from ems.storage_tests.test_storage import delivery
from ems.tests.test_ems import single
from preview.memory import MemoryBridge, Problem

from .helpers import host, principal, running


def test_scope_and_expiry():
    with host() as (_, clients, server, _):
        with pytest.raises(ValueError):
            MemoryBridge(clients["OPERATOR"], secrets.token_urlsafe(32))
        for who, op in [
            (principal("old", "ERS", expired=True), "session"),
            (principal("writer", "ERS"), "list_memories"),
        ]:
            with pytest.raises(StorageError, match="EMS_PERMISSION_DENIED"):
                server.service.execute(who, op, {})


def test_delivery_recovery_and_order():
    with host() as (operator, clients, server, _):
        people = list(server.directory.entries)
        pair = secrets.token_urlsafe(32)
        with running(server.service, people) as other:
            port = other.server_port
            client = EMSClient(
                f"http://127.0.0.1:{port}", clients["ERS"]._token, timeout=0.3
            )
            bridge = MemoryBridge(client, pair)
            old = delivery()
            late = delivery().response.replace(b"03:00:00+03:00", b"03:00:03+03:00")
            ticket = bridge.issue(late)
            with pytest.raises(Problem, match="PAIRING_DENIED"):
                bridge.save("", ticket, old.ers_version)
            with pytest.raises(Problem, match="OBSERVATION_EXPIRED"):
                bridge.save(pair, uuid4().hex, old.ers_version)
        with pytest.raises(Problem, match="EMS_UNAVAILABLE"):
            bridge.save(pair, ticket, old.ers_version)
        assert not list(operator.memories())
        with running(server.service, people, port=port):
            assert (
                bridge.save(pair, ticket, old.ers_version)["status"]
                == "MEMORY_CREATED_WITH_UNCERTAINTY"
            )
            assert (
                bridge.save(pair, ticket, old.ers_version)["status"]
                == "MEMORY_ALREADY_EXISTS"
            )
            bridge.save(pair, bridge.issue(old.response), old.ers_version)
            rows = list(operator.memories())
            assert len(rows) == 2 and not list(clients["foreign"].memories())
            assert rows[0]["observation_timestamp"] < rows[1]["observation_timestamp"]
            for _ in range(16):
                bridge.issue(old.response)
            with pytest.raises(Problem, match="OBSERVATION_EXPIRED"):
                bridge.save(pair, ticket, old.ers_version)
        bridge.close()
        assert not bridge.pending


def test_contradictory_logits():
    with host() as (operator, clients, _, _):
        bridge = MemoryBridge(clients["ERS"], secrets.token_urlsafe(32))
        data = single()
        row = data["estimate"]["modalities"]["vision"]["evidence"][0]
        row["raw_logits"] = dict.fromkeys(row["scores"], 0)
        bad = delivery(data)
        with pytest.raises(Problem, match="EMS_INELIGIBLE"):
            bridge.save(bridge.pair, bridge.issue(bad.response), bad.ers_version)
        assert not list(operator.memories())
        bridge.close()


def test_save_budget_and_expiration():
    with host() as (reader, clients, _, _):
        bridge = MemoryBridge(clients["ERS"], secrets.token_urlsafe(32))
        event = delivery()
        ticket = bridge.issue(event.response)
        _, seq, raw = bridge.pending[ticket]
        bridge.pending[ticket] = (0, seq, raw)
        bridge.prune()
        assert not bridge.pending
        assert bridge.issue(bytes(4194305)) is None
        for _ in range(12):
            with pytest.raises(Problem, match="PAIRING_DENIED"):
                bridge.save("", ticket, event.ers_version)
        with pytest.raises(Problem, match="EMS_BUSY"):
            bridge.save(bridge.pair, ticket, event.ers_version)
        assert not list(reader.memories())
        bridge.close()


@pytest.mark.parametrize("missing", ["config", "artifact", "model", "calibration"])
def test_incomplete_provenance_no_memory(missing):
    with host() as (operator, clients, _, _):
        bridge = MemoryBridge(clients["ERS"], secrets.token_urlsafe(32))
        data = single()
        row = data["estimate"]["modalities"]["vision"]["evidence"][0]
        if missing == "config":
            data.pop("config_sha256")
        elif missing == "artifact":
            data["model_artifact_sha256"].pop("vision")
        elif missing == "model":
            row.pop("model")
        else:
            row["uncertainty"].pop("calibration")
        incomplete = delivery(data)
        with pytest.raises(Problem, match="EMS_INELIGIBLE"):
            bridge.save(
                bridge.pair, bridge.issue(incomplete.response), incomplete.ers_version
            )
        assert not list(operator.memories())
        bridge.close()

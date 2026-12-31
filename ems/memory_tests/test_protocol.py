import json

import pytest
from eon_ems.memory.service import MemoryService
from eon_ems.storage import StorageError

from ems.storage_tests.test_storage import A, delivery


def test_decisions_and_protocol(core):
    service = MemoryService(core)
    for payload in (
        b"null",
        b"{}",
        b'{"version":"memory-1","op":"list","filters":{},"access":true}',
        b'{"version":"memory-1","op":"process","response_b64":"!!!!","context":{},"ers_version":"x"}',
    ):
        assert json.loads(service.handle(A, payload))["error"] == "INVALID_REQUEST"
    created = core.process_event(A, delivery())
    assert (
        core.get_decision(A, created["result"]["event_id"])["result"]
        == created["result"]
    )
    ep = core.create_episode(A, [created["id"]], "registered")["result"]
    with pytest.raises(StorageError, match="VERSION_REQUIRED"):
        core.store.update_episode(A, ep["id"], "overwrite")
    assert core.get_episode(A, ep["id"])["result"]["tag"] == "registered"

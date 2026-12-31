import os

import pytest
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import SQLiteStore


@pytest.fixture
def core(tmp_path):
    store = SQLiteStore(
        tmp_path / "memory", os.urandom(32), ttl=600, create=True, timeout_ms=150
    )
    yield MemoryEngine(store, Policy(True))
    store.close()

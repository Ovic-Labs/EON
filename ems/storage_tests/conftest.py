import os

import pytest
from eon_ems.storage import SQLiteStore


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / "data.db"
    key = os.urandom(32)
    db = SQLiteStore(path, key, ttl=600, create=True, timeout_ms=50)
    yield db, path, key
    db.close()

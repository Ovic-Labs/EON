import os
from datetime import UTC, datetime

import pytest
from eon_ems.intelligence import Intelligence
from eon_ems.memory import MemoryEngine, Policy
from eon_ems.storage import SQLiteStore

from .helpers import OPT, A


@pytest.fixture
def host(tmp_path):
    t = [datetime(2020, 1, 3, tzinfo=UTC)]
    db = SQLiteStore(
        tmp_path / "data", os.urandom(32), ttl=600, clock=lambda: t[0], create=True
    )
    core = MemoryEngine(db, Policy(True))
    yield core, Intelligence(core, A, OPT), t
    db.close()

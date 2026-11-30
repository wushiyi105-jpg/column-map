import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="column-map-tests-"))
os.environ.setdefault("COLUMN_MAP_DB", str(_TMP / "test.db"))
os.environ.setdefault("COLUMN_MAP_SETTINGS", str(_TMP / "settings.json"))

from column_map.adapters import db  # noqa: E402
from column_map.app import service  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database():
    db.reset_db()
    service.configure_store(db.store)
    yield

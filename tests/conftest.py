import os
import tempfile
from pathlib import Path

os.environ.setdefault("COLUMN_MAP_DB", str(Path(tempfile.mkdtemp()) / "test.db"))

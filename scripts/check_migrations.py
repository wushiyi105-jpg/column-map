"""CI 迁移核对：空库建到 head；v0.1.1 旧 records 库（有无版本表）都能升级且保留旧数据。"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEW_TABLES = {"schemas", "mappings", "mapping_revisions", "runs", "run_rows", "row_issues", "assistant_drafts"}


def _upgrade(db: Path) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db}")
    with sqlite3.connect(db) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        versioned = False
        if "alembic_version" in tables:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            versioned = bool(row and row[0])
    if "records" in tables and not versioned:
        command.stamp(cfg, "0001")
    command.upgrade(cfg, "head")


def _tables(db: Path) -> list[str]:
    with sqlite3.connect(db) as conn:
        return sorted(row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"))


def _legacy_db(db: Path, with_version: bool) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE records (id VARCHAR(24) PRIMARY KEY, kind VARCHAR(48) NOT NULL, "
            "status VARCHAR(16) NOT NULL, fields JSON NOT NULL, result JSON NOT NULL, "
            "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        )
        conn.execute(
            "INSERT INTO records VALUES (?,?,?,?,?,?,?)",
            ("r-legacy-1", "old", "done", "{}", "{}", "2026-11-01 00:00:00", "2026-11-01 00:00:00"),
        )
        if with_version:
            conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
            conn.execute("INSERT INTO alembic_version VALUES ('0001')")
        conn.commit()


def check_empty() -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="column-map-empty-", ignore_cleanup_errors=True) as temp:
        db = Path(temp) / "empty.db"
        _upgrade(db)
        tables = _tables(db)
        return {"database": "empty", "tables": tables, "required_present": NEW_TABLES.issubset(set(tables))}


def check_legacy(with_version: bool) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="column-map-legacy-", ignore_cleanup_errors=True) as temp:
        db = Path(temp) / ("legacy-versioned.db" if with_version else "legacy-unversioned.db")
        _legacy_db(db, with_version)
        _upgrade(db)
        with sqlite3.connect(db) as conn:
            old_count = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
            version = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        tables = set(_tables(db))
        return {
            "database": "legacy-v0.1.1-versioned" if with_version else "legacy-v0.1.1-unversioned",
            "records_preserved": old_count == 1,
            "version": version,
            "new_tables_present": NEW_TABLES.issubset(tables),
        }


if __name__ == "__main__":
    result = {"empty": check_empty(), "legacy": check_legacy(True), "legacy_no_version": check_legacy(False)}
    assert result["empty"]["required_present"], result
    assert result["legacy"]["records_preserved"] and result["legacy"]["new_tables_present"], result
    assert result["legacy_no_version"]["records_preserved"] and result["legacy_no_version"]["new_tables_present"], result
    print(json.dumps(result, ensure_ascii=False, indent=2))

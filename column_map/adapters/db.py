"""SQLite 适配器：ORM 读模型 + 原始连接 IMMEDIATE 写事务。业务层不导入这里。"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from column_map.domain.models import Issue, Rule, Schema, TargetField
from column_map.ports.store import RevisionConflict
from column_map.seed import SEED_MAPPINGS, SEED_RUNS, SEED_SCHEMAS

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("COLUMN_MAP_DB", str(ROOT / "data" / "column-map.db")))


class Base(DeclarativeBase):
    pass


class Record(Base):
    """v0.1.1 旧表：升级时保留，不参与新工作台。"""

    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class SchemaRow(Base):
    __tablename__ = "schemas"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MappingRow(Base):
    __tablename__ = "mappings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    schema_id: Mapped[str] = mapped_column(String(32), ForeignKey("schemas.id"), nullable=False)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    source_headers: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    sample_text: Mapped[str] = mapped_column(String, nullable=False, default="")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MappingRevisionRow(Base):
    __tablename__ = "mapping_revisions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    mapping_id: Mapped[str] = mapped_column(String(32), ForeignKey("mappings.id"), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    rules: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    note: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    __table_args__ = (UniqueConstraint("mapping_id", "revision", name="uq_mapping_revision"),)


class RunRow(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    mapping_id: Mapped[str] = mapped_column(String(32), ForeignKey("mappings.id"), nullable=False, index=True)
    mapping_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_id: Mapped[str] = mapped_column(String(32), nullable=False)
    source_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    source_text: Mapped[str] = mapped_column(String, nullable=False, default="")
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pass_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    issue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_csv: Mapped[str] = mapped_column(String, nullable=False, default="")
    output_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    rules: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RunOutputRow(Base):
    __tablename__ = "run_rows"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("runs.id"), nullable=False, index=True)
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)
    values: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class RowIssueRow(Base):
    __tablename__ = "row_issues"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("runs.id"), nullable=False, index=True)
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)
    target_field: Mapped[str] = mapped_column(String(60), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(String(240), nullable=False)
    raw_value: Mapped[str] = mapped_column(String(160), nullable=False, default="")


class AssistantDraftRow(Base):
    __tablename__ = "assistant_drafts"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    fields: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


DB_PATH.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{DB_PATH}", future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def init_db() -> None:
    """用 Alembic 建/升级 schema，再补内置样例。旧 records 表保留。"""
    import logging

    from alembic import command
    from alembic.config import Config

    logging.getLogger("alembic").setLevel(logging.WARNING)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{DB_PATH}")
    from sqlalchemy import inspect

    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        stamped = ""
        if "alembic_version" in tables:
            stamped = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() or ""
    if "records" in tables and not stamped:
        # v0.1.1 用 metadata.create_all 建库，没有版本表（或只留下空表）；先标记 0001 再升级，避免重复建 records。
        command.stamp(cfg, "0001")
    command.upgrade(cfg, "head")
    ensure_seed()


def reset_db() -> None:
    """测试用：清空全部表（含版本表）后重跑迁移与种子，保证每次都是真实升级路径。"""
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    init_db()


def schema_from_row(row: SchemaRow) -> Schema:
    fields = tuple(
        TargetField(
            name=item["name"],
            label=item.get("label", item["name"]),
            required=bool(item.get("required")),
            kind=item.get("kind", "text"),
            hint=item.get("hint", ""),
        )
        for item in row.fields
    )
    return Schema(id=row.id, name=row.name, description=row.description, fields=fields)


def schema_dict(row: SchemaRow) -> dict[str, Any]:
    model = schema_from_row(row)
    return {**model.to_dict(), "field_count": len(model.fields), "required_count": sum(1 for f in model.fields if f.required)}


def ensure_seed() -> None:
    with SessionLocal() as db:
        if db.scalar(select(SchemaRow.id).limit(1)) is not None:
            return
    with SessionLocal.begin() as db:
        now = _now()
        for item in SEED_SCHEMAS:
            db.add(
                SchemaRow(
                    id=item["id"],
                    name=item["name"],
                    description=item["description"],
                    fields=item["fields"],
                    created_at=now,
                )
            )
        db.flush()
        for item in SEED_MAPPINGS:
            from column_map.domain.source import read_source

            headers = read_source(item["sample_text"]).headers
            db.add(
                MappingRow(
                    id=item["id"],
                    name=item["name"],
                    schema_id=item["schema_id"],
                    source_name=item["source_name"],
                    source_headers=_dedupe_headers(headers),
                    sample_text=item["sample_text"],
                    revision=1,
                    status="active",
                    created_at=now,
                    updated_at=now,
                )
            )
            db.add(
                MappingRevisionRow(
                    id=f"{item['id']}-r1",
                    mapping_id=item["id"],
                    revision=1,
                    rules=item["rules"],
                    note=item["note"],
                    created_at=now,
                )
            )
    _seed_runs()


def _dedupe_headers(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for index, raw in enumerate(headers, start=1):
        name = raw.strip() or f"第{index}列"
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name}#{seen[name]}")
    return out


def _seed_runs() -> None:
    from column_map.domain.runner import execute
    from column_map.domain.source import read_source

    with SessionLocal() as db:
        if db.scalar(select(RunRow.id).limit(1)) is not None:
            return
    for spec in SEED_RUNS:
        mapping = next(item for item in SEED_MAPPINGS if item["id"] == spec["mapping_id"])
        schema_row = next(item for item in SEED_SCHEMAS if item["id"] == mapping["schema_id"])
        schema = Schema(
            id=schema_row["id"],
            name=schema_row["name"],
            description=schema_row["description"],
            fields=tuple(TargetField(**field) for field in schema_row["fields"]),
        )
        table = read_source(mapping["sample_text"])
        result = execute(schema, table.headers, table.rows, table.source_rows, [Rule(**rule) for rule in mapping["rules"]])
        store.create_run(
            run_id=spec["id"],
            mapping_id=mapping["id"],
            mapping_revision=1,
            schema_id=mapping["schema_id"],
            source_name=mapping["source_name"],
            source_text=mapping["sample_text"],
            source_sha256=_sha(mapping["sample_text"]),
            row_count=result.total_rows,
            pass_count=result.pass_rows,
            issue_count=len(result.issues),
            issues=result.issues,
            output_csv=result.output_csv,
            output_sha256=result.output_sha256,
            created_at=spec["created_at"],
        )


def _sha(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _mapping_rules(db: Session, mapping_id: str, revision: int) -> list[dict[str, Any]]:
    row = db.scalar(
        select(MappingRevisionRow).where(
            MappingRevisionRow.mapping_id == mapping_id, MappingRevisionRow.revision == revision
        )
    )
    return list(row.rules) if row else []


def _mapping_obj(db: Session, row: MappingRow) -> dict[str, Any]:
    schema_row = db.get(SchemaRow, row.schema_id)
    rules = _mapping_rules(db, row.id, row.revision)
    revisions = db.scalars(
        select(MappingRevisionRow)
        .where(MappingRevisionRow.mapping_id == row.id)
        .order_by(MappingRevisionRow.revision.desc())
    ).all()
    return {
        "id": row.id,
        "name": row.name,
        "schema": schema_dict(schema_row) if schema_row else None,
        "source_name": row.source_name,
        "headers": list(row.source_headers),
        "sample_text": row.sample_text,
        "revision": row.revision,
        "status": row.status,
        "rules": rules,
        "revisions": [
            {"revision": item.revision, "note": item.note, "created_at": item.created_at.isoformat(), "rule_count": len(item.rules)}
            for item in revisions
        ],
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def _run_obj(row: RunRow, mapping_name: str = "", schema_name: str = "") -> dict[str, Any]:
    return {
        "id": row.id,
        "mapping_id": row.mapping_id,
        "mapping_name": mapping_name,
        "mapping_revision": row.mapping_revision,
        "schema_id": row.schema_id,
        "schema_name": schema_name,
        "source_name": row.source_name,
        "source_sha256": row.source_sha256,
        "row_count": row.row_count,
        "pass_count": row.pass_count,
        "issue_count": row.issue_count,
        "output_sha256": row.output_sha256,
        "rules": list(row.rules),
        "created_at": row.created_at.isoformat(),
    }


class SqlStore:
    def list_schemas(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(select(SchemaRow).order_by(SchemaRow.id)).all()
            return [schema_dict(row) for row in rows]

    def get_schema(self, schema_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(SchemaRow, schema_id)
            return schema_dict(row) if row else None

    def get_schema_model(self, schema_id: str) -> Schema | None:
        with SessionLocal() as db:
            row = db.get(SchemaRow, schema_id)
            return schema_from_row(row) if row else None

    def list_mappings(self) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(select(MappingRow).order_by(MappingRow.created_at)).all()
            out = []
            for row in rows:
                obj = _mapping_obj(db, row)
                latest = db.scalars(
                    select(RunRow).where(RunRow.mapping_id == row.id).order_by(RunRow.created_at.desc()).limit(1)
                ).first()
                obj["latest_run"] = _run_obj(latest) if latest else None
                out.append(obj)
            return out

    def get_mapping(self, mapping_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(MappingRow, mapping_id)
            if row is None:
                return None
            obj = _mapping_obj(db, row)
            latest = db.scalars(
                select(RunRow).where(RunRow.mapping_id == row.id).order_by(RunRow.created_at.desc()).limit(1)
            ).first()
            obj["latest_run"] = _run_obj(latest) if latest else None
            return obj

    def create_mapping(
        self,
        *,
        name: str,
        schema_id: str,
        source_name: str,
        headers: list[str],
        sample_text: str,
        rules: list[Rule],
        note: str,
    ) -> str:
        mapping_id = f"m-{uuid4().hex[:10]}"
        now = _now()
        with SessionLocal.begin() as db:
            if db.get(SchemaRow, schema_id) is None:
                raise KeyError(schema_id)
            db.add(
                MappingRow(
                    id=mapping_id,
                    name=name,
                    schema_id=schema_id,
                    source_name=source_name,
                    source_headers=headers,
                    sample_text=sample_text,
                    revision=1,
                    status="active",
                    created_at=now,
                    updated_at=now,
                )
            )
            db.add(
                MappingRevisionRow(
                    id=f"{mapping_id}-r1",
                    mapping_id=mapping_id,
                    revision=1,
                    rules=[rule.to_dict() for rule in rules],
                    note=note,
                    created_at=now,
                )
            )
        return mapping_id

    def update_mapping(
        self,
        mapping_id: str,
        base_revision: int,
        *,
        name: str,
        rules: list[Rule],
        note: str,
        sample_text: str | None = None,
        source_name: str | None = None,
        headers: list[str] | None = None,
    ) -> int:
        """在 BEGIN IMMEDIATE 锁内校验版本、写新 revision。旧页面返回 409。"""
        conn = sqlite3.connect(str(DB_PATH), timeout=8, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM mappings WHERE id = ?", (mapping_id,)).fetchone()
            if row is None:
                conn.rollback()
                raise KeyError(mapping_id)
            current = int(row["revision"])
            if current != base_revision:
                conn.rollback()
                raise RevisionConflict(current)
            now = _now().isoformat()
            new_revision = current + 1
            conn.execute(
                "INSERT INTO mapping_revisions (id,mapping_id,revision,rules,note,created_at) VALUES (?,?,?,?,?,?)",
                (f"{mapping_id}-r{new_revision}", mapping_id, new_revision, json.dumps([r.to_dict() for r in rules], ensure_ascii=False), note[:240], now),
            )
            sets = ["revision = ?", "name = ?", "updated_at = ?"]
            params: list[Any] = [new_revision, name, now]
            if sample_text is not None:
                sets.append("sample_text = ?")
                params.append(sample_text)
            if source_name is not None:
                sets.append("source_name = ?")
                params.append(source_name)
            if headers is not None:
                sets.append("source_headers = ?")
                params.append(json.dumps(headers, ensure_ascii=False))
            params.append(mapping_id)
            conn.execute(f"UPDATE mappings SET {', '.join(sets)} WHERE id = ?", params)
            conn.commit()
            return new_revision
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_run(
        self,
        *,
        run_id: str,
        mapping_id: str,
        mapping_revision: int,
        schema_id: str,
        source_name: str,
        source_text: str,
        source_sha256: str,
        row_count: int,
        pass_count: int,
        issue_count: int,
        issues: list[Issue],
        output_csv: str,
        output_sha256: str,
        created_at: str,
        rules: list[dict[str, Any]] | None = None,
    ) -> None:
        with SessionLocal.begin() as db:
            if rules is None:
                revision_row = db.scalar(
                    select(MappingRevisionRow).where(
                        MappingRevisionRow.mapping_id == mapping_id,
                        MappingRevisionRow.revision == mapping_revision,
                    )
                )
                rules = list(revision_row.rules) if revision_row else []
            db.add(
                RunRow(
                    id=run_id,
                    mapping_id=mapping_id,
                    mapping_revision=mapping_revision,
                    schema_id=schema_id,
                    source_name=source_name,
                    source_text=source_text,
                    source_sha256=source_sha256,
                    row_count=row_count,
                    pass_count=pass_count,
                    issue_count=issue_count,
                    output_csv=output_csv,
                    output_sha256=output_sha256,
                    rules=rules,
                    created_at=_dt(created_at),
                )
            )
            for issue in issues:
                db.add(
                    RowIssueRow(
                        id=uuid4().hex[:16],
                        run_id=run_id,
                        source_row=issue.source_row,
                        target_field=issue.target,
                        code=issue.code,
                        message=issue.message,
                        raw_value=issue.raw_value,
                    )
                )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(RunRow, run_id)
            if row is None:
                return None
            mapping = db.get(MappingRow, row.mapping_id)
            schema_row = db.get(SchemaRow, row.schema_id)
            issues = db.scalars(
                select(RowIssueRow).where(RowIssueRow.run_id == run_id).order_by(RowIssueRow.source_row, RowIssueRow.id)
            ).all()
            data = _run_obj(
                row,
                mapping.name if mapping else "",
                schema_row.name if schema_row else "",
            )
            data["source_text"] = row.source_text
            data["output_csv"] = row.output_csv
            data["schema"] = schema_dict(schema_row) if schema_row else None
            data["issues"] = [
                {
                    "source_row": item.source_row,
                    "target": item.target_field,
                    "code": item.code,
                    "message": item.message,
                    "raw_value": item.raw_value,
                }
                for item in issues
            ]
            return data

    def list_runs(self, limit: int = 30, mapping_id: str | None = None) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            query = select(RunRow).order_by(RunRow.created_at.desc()).limit(limit)
            if mapping_id:
                query = select(RunRow).where(RunRow.mapping_id == mapping_id).order_by(RunRow.created_at.desc()).limit(limit)
            rows = db.scalars(query).all()
            out = []
            for row in rows:
                mapping = db.get(MappingRow, row.mapping_id)
                schema_row = db.get(SchemaRow, row.schema_id)
                out.append(_run_obj(row, mapping.name if mapping else "", schema_row.name if schema_row else ""))
            return out

    def latest_run(self, mapping_id: str) -> dict[str, Any] | None:
        runs = self.list_runs(limit=1, mapping_id=mapping_id)
        return runs[0] if runs else None

    def save_draft(self, fields: dict[str, Any], result: dict[str, Any]) -> str:
        draft_id = uuid4().hex[:12]
        with SessionLocal.begin() as db:
            db.add(AssistantDraftRow(id=draft_id, fields=fields, result=result, created_at=_now()))
        return draft_id

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(AssistantDraftRow, draft_id)
            if row is None:
                return None
            return {"id": row.id, "fields": row.fields, "result": row.result}

    def save_review(self, fields: dict[str, Any], result: dict[str, Any], review_id: str) -> str:
        with SessionLocal.begin() as db:
            existing = db.get(Record, review_id)
            if existing is not None and existing.kind == "column-review":
                return review_id
            db.add(Record(id=review_id, kind="column-review", status="draft", fields=fields, result=result))
        return review_id

    def get_review(self, review_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Record, review_id)
            if row is None or row.kind != "column-review":
                return None
            return {
                "id": row.id,
                "kind": row.kind,
                "status": row.status,
                "fields": row.fields,
                "result": row.result,
                "created_at": row.created_at.isoformat(),
            }

    def update_review(
        self, review_id: str, expected_revision: int, fields: dict[str, Any], result: dict[str, Any],
    ) -> int:
        """在 SQLite IMMEDIATE 锁内比较 revision，再写整个快照；旧页面返回 409。"""
        conn = sqlite3.connect(str(DB_PATH), timeout=8, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT fields FROM records WHERE id = ?", (review_id,)).fetchone()
            if row is None:
                conn.rollback()
                raise KeyError(review_id)
            current_fields = json.loads(row["fields"])
            current = int(current_fields.get("revision", 0))
            if current != expected_revision:
                conn.rollback()
                raise RevisionConflict(current)
            next_fields = dict(fields)
            next_fields["revision"] = current + 1
            conn.execute(
                "UPDATE records SET status = ?, fields = ?, result = ? WHERE id = ?",
                ("draft", json.dumps(next_fields, ensure_ascii=False), json.dumps(result, ensure_ascii=False), review_id),
            )
            conn.commit()
            return current + 1
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_reviews(self, limit: int = 20) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(
                select(Record).where(Record.kind == "column-review")
                .order_by(Record.created_at.desc()).limit(limit)
            ).all()
            return [
                {"id": r.id, "status": r.status, "summary": r.result.get("summary", ""),
                 "created_at": r.created_at.isoformat()}
                for r in rows
            ]


store = SqlStore()

__all__ = ["DB_PATH", "SqlStore", "engine", "init_db", "reset_db", "store"]

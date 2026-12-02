"""存储契约：应用层只依赖这里，不直接碰 SQLAlchemy。"""

from __future__ import annotations

from typing import Any, Protocol

from column_map.domain.models import Issue, Rule


class RevisionConflict(RuntimeError):
    """映射版本已前进；旧页面保存被拒绝，交由页面展示当前版本。"""

    def __init__(self, current: int) -> None:
        self.current = current
        super().__init__(f"映射已更新到 revision {current}")


class Store(Protocol):
    def list_schemas(self) -> list[dict[str, Any]]: ...
    def get_schema(self, schema_id: str) -> dict[str, Any] | None: ...
    def list_mappings(self) -> list[dict[str, Any]]: ...
    def get_mapping(self, mapping_id: str) -> dict[str, Any] | None: ...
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
    ) -> str: ...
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
    ) -> int: ...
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
    ) -> None: ...
    def get_run(self, run_id: str) -> dict[str, Any] | None: ...
    def list_runs(self, limit: int = 30, mapping_id: str | None = None) -> list[dict[str, Any]]: ...
    def latest_run(self, mapping_id: str) -> dict[str, Any] | None: ...
    def save_draft(self, fields: dict[str, Any], result: dict[str, Any]) -> str: ...
    def get_draft(self, draft_id: str) -> dict[str, Any] | None: ...
    def save_review(self, fields: dict[str, Any], result: dict[str, Any], review_id: str) -> str: ...
    def get_review(self, review_id: str) -> dict[str, Any] | None: ...
    def update_review(
        self, review_id: str, expected_revision: int, fields: dict[str, Any], result: dict[str, Any],
    ) -> int: ...
    def list_reviews(self, limit: int = 20) -> list[dict[str, Any]]: ...


__all__ = ["RevisionConflict", "Store"]

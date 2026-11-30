"""领域模型：目标表结构、映射规则、运行结果。金额与行号都用可复核的基本类型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TargetField:
    name: str
    label: str
    required: bool = False
    kind: str = "text"  # text | date | int | decimal
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "required": self.required,
            "kind": self.kind,
            "hint": self.hint,
        }


@dataclass(frozen=True)
class Schema:
    id: str
    name: str
    description: str
    fields: tuple[TargetField, ...]

    def field(self, name: str) -> TargetField | None:
        return next((item for item in self.fields if item.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "fields": [item.to_dict() for item in self.fields],
        }


@dataclass(frozen=True)
class Rule:
    target: str
    source: str
    transform: str = "trim"
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "source": self.source,
            "transform": self.transform,
            "params": dict(self.params),
        }


@dataclass
class Issue:
    source_row: int
    target: str
    code: str
    message: str
    raw_value: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_row": self.source_row,
            "target": self.target,
            "code": self.code,
            "message": self.message,
            "raw_value": self.raw_value,
        }


@dataclass
class RunResult:
    rows: list[list[str]]
    issues: list[Issue]
    total_rows: int
    pass_rows: int
    issue_rows: int
    output_csv: str
    errors_csv: str
    output_sha256: str

    def summary(self) -> dict[str, Any]:
        return {
            "total_rows": self.total_rows,
            "pass_rows": self.pass_rows,
            "issue_rows": self.issue_rows,
            "issue_count": len(self.issues),
            "output_sha256": self.output_sha256,
        }


__all__ = ["Issue", "Rule", "RunResult", "Schema", "TargetField"]

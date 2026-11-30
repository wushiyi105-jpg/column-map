"""运行器：校验映射、逐行转换、生成目标 CSV 与错误清单。全程可复算。"""

from __future__ import annotations

import hashlib
import io
from typing import Any

from .errors import DomainError, TransformError, short
from .models import Issue, Rule, RunResult, Schema
from .source import SourceTable, csv_bytes, read_source
from .transform import apply_transform, describe, format_params, parse_params


def rule_from_form(target: str, source: str, transform: str, params_raw: str) -> Rule:
    return Rule(target=target, source=source, transform=transform, params=parse_params(transform, params_raw))


def validate_rules(schema: Schema, headers: list[str], rules: list[Rule]) -> list[Rule]:
    """结构校验：目标字段存在、源列存在、必填已映射。同一源列允许拆到多个目标。"""
    if not rules:
        raise DomainError("至少要映射一个目标字段")
    seen_targets: set[str] = set()
    for rule in rules:
        if schema.field(rule.target) is None:
            raise DomainError(f"目标字段不存在：{rule.target}")
        if rule.target in seen_targets:
            raise DomainError(f"目标字段重复映射：{rule.target}")
        seen_targets.add(rule.target)
        if rule.source not in headers:
            raise DomainError(f"源列不存在：{rule.source}")
    missing = [field.name for field in schema.fields if field.required and field.name not in seen_targets]
    if missing:
        labels = []
        for name in missing:
            field = schema.field(name)
            labels.append(field.label if field else name)
        raise DomainError(f"必填目标字段还没映射：{'、'.join(labels)}")
    return rules


def _errors_csv(issues: list[Issue]) -> str:
    buffer = io.StringIO()
    import csv as _csv

    writer = _csv.writer(buffer, lineterminator="\n")
    writer.writerow(["行号", "目标字段", "错误码", "原始值", "说明"])
    for issue in issues:
        writer.writerow([issue.source_row, issue.target, issue.code, issue.raw_value, issue.message])
    return buffer.getvalue()


def _convert_cell(
    schema: Schema, rule: Rule, raw: str
) -> tuple[str, tuple[str, str] | None]:
    """单个单元格的唯一判定入口：空值先按必填/可选处理，再走白名单转换。"""
    field = schema.field(rule.target)
    if not raw.strip():
        if field and field.required:
            return "", ("required_empty", f"必填字段「{field.label}」为空")
        return "", None
    try:
        value = apply_transform(rule.transform, rule.params, raw)
    except TransformError as exc:
        return "", (exc.code, exc.message)
    if field and field.required and not value.strip():
        return value, ("required_empty", f"必填字段「{field.label}」为空")
    return value, None


def execute(
    schema: Schema,
    headers: list[str],
    rows: list[dict[str, str]],
    source_rows: list[int],
    rules: list[Rule],
) -> RunResult:
    validate_rules(schema, headers, rules)
    output: list[list[str]] = []
    issues: list[Issue] = []
    for row, source_row in zip(rows, source_rows, strict=True):
        values: dict[str, str] = {}
        row_issues: list[Issue] = []
        for rule in rules:
            raw = row.get(rule.source, "")
            value, error = _convert_cell(schema, rule, raw)
            values[rule.target] = value
            if error:
                row_issues.append(
                    Issue(
                        source_row=source_row,
                        target=rule.target,
                        code=error[0],
                        message=error[1],
                        raw_value=short(raw, 80),
                    )
                )
        if row_issues:
            issues.extend(row_issues)
        else:
            output.append([values.get(field.name, "") for field in schema.fields])
    header = [field.name for field in schema.fields]
    output_csv = csv_bytes(output, header)
    return RunResult(
        rows=output,
        issues=issues,
        total_rows=len(rows),
        pass_rows=len(output),
        issue_rows=len({issue.source_row for issue in issues}),
        output_csv=output_csv,
        errors_csv=_errors_csv(issues),
        output_sha256=hashlib.sha256(output_csv.encode("utf-8")).hexdigest(),
    )


def run_text(schema: Schema, rules: list[Rule], text: str) -> tuple[SourceTable, RunResult]:
    table = read_source(text)
    result = execute(schema, table.headers, table.rows, table.source_rows, rules)
    return table, result


def preview_text(schema: Schema, rules: list[Rule], text: str, limit: int = 5) -> dict[str, Any]:
    """只跑前几行做试跑；仍走同一转换函数与必填规则，不产生第二套逻辑。"""
    table = read_source(text)
    validate_rules(schema, table.headers, rules)
    take = min(limit, len(table.rows))
    detail: list[dict[str, Any]] = []
    pass_rows = 0
    issue_cells = 0
    for row, source_row in zip(table.rows[:take], table.source_rows[:take], strict=True):
        cells = []
        row_ok = True
        for rule in rules:
            raw = row.get(rule.source, "")
            value, error = _convert_cell(schema, rule, raw)
            if error:
                row_ok = False
                issue_cells += 1
                cells.append({"target": rule.target, "value": "", "ok": False, "message": error[1]})
                continue
            cells.append({"target": rule.target, "value": value, "ok": True, "message": ""})
        if row_ok:
            pass_rows += 1
        detail.append({"source_row": source_row, "cells": cells, "ok": row_ok})
    return {
        "rows": detail,
        "result": {
            "total_rows": take,
            "pass_rows": pass_rows,
            "issue_rows": take - pass_rows,
            "issue_count": issue_cells,
        },
        "rules": [rule_public(rule, schema) for rule in rules],
    }


def rule_public(rule: Rule, schema: Schema | None = None) -> dict[str, Any]:
    field = schema.field(rule.target) if schema else None
    label = field.label if field else rule.target
    return {
        "target": rule.target,
        "label": label,
        "source": rule.source,
        "transform": rule.transform,
        "params": rule.params,
        "params_raw": format_params(rule.transform, rule.params),
        "describe": describe(rule.transform, rule.params),
    }


__all__ = [
    "execute",
    "preview_text",
    "rule_from_form",
    "rule_public",
    "run_text",
    "validate_rules",
]

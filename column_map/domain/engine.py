"""白名单列转换：trim、upper、date、int，错误带行号。"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from ._base import DomainError, finish, rows, table_section


def convert(value: str, kind: str) -> str:
    if kind == "trim":
        return value.strip()
    if kind == "upper":
        return value.strip().upper()
    if kind == "date":
        raw = value.strip().replace("/", "-")
        for fmt in ("%Y-%m-%d", "%m-%d-%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        raise DomainError("日期无法识别")
    if kind == "int":
        return str(int(value))
    raise DomainError(f"不支持的转换：{kind}")


def run(fields: dict[str, Any]) -> dict[str, Any]:
    source = rows(str(fields.get("source", "")), ("姓名",), "源表")
    if not source:
        raise DomainError("源表没有数据行")
    required = [x.strip() for x in str(fields.get("required", "")).split(",") if x.strip()]
    mapping: list[tuple[str, str, str]] = []
    for line in str(fields.get("mapping", "")).splitlines():
        line = line.strip()
        if not line:
            continue
        if "=" not in line or ":" not in line.split("=", 1)[1]:
            raise DomainError(f"映射格式应为 target=source:type：{line}")
        target, rest = line.split("=", 1)
        src, kind = rest.rsplit(":", 1)
        mapping.append((target.strip(), src.strip(), kind.strip()))
    out, issues = [], []
    for idx, row in enumerate(source, start=2):
        item: dict[str, str] = {}
        for target, src, kind in mapping:
            if src not in row:
                issues.append([idx, target, f"源列不存在：{src}"])
                continue
            raw = row[src]
            try:
                item[target] = convert(raw, kind)
            except DomainError as exc:
                issues.append([idx, target, f"{raw!r}：{exc}"])
        for col in required:
            if not item.get(col, "").strip() and not any(i[0] == idx and i[1] == col for i in issues):
                issues.append([idx, col, "必填值为空"])
        if not any(i[0] == idx for i in issues):
            out.append([item.get(t, "") for t, _, _ in mapping])
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([t for t, _, _ in mapping])
    writer.writerows(out)
    status = "partial" if issues else "ok"
    error_rows = len({i[0] for i in issues})
    summary = f"{len(out)} 行通过，{error_rows} 行有错。"
    sections = [table_section("转换预览", [t for t, _, _ in mapping], out),
                table_section("错误行", ["行号", "字段", "问题"], issues)]
    metrics = [{"label": "通过行", "value": str(len(out))},
               {"label": "错误行", "value": str(error_rows), "tone": "bad" if issues else "good"}]
    return finish(status, "列映射运行", summary, metrics,
                  sections, "目标表.csv", [t for t, _, _ in mapping], out)

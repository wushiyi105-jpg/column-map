"""源 CSV 读取：去 BOM、重复表头改名、保留原始行号。"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from .errors import DomainError


@dataclass
class SourceTable:
    headers: list[str]
    rows: list[dict[str, str]]
    source_rows: list[int]
    duplicates: list[dict[str, object]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.rows)


def _dedupe(header: list[str]) -> tuple[list[str], list[dict[str, object]]]:
    seen: dict[str, int] = {}
    renamed: list[str] = []
    groups: dict[str, list[str]] = {}
    for index, raw in enumerate(header, start=1):
        name = str(raw).strip() or f"第{index}列"
        count = seen.get(name, 0) + 1
        seen[name] = count
        final = name if count == 1 else f"{name}#{count}"
        renamed.append(final)
        groups.setdefault(name, []).append(final)
    duplicates = [
        {"header": name, "count": len(names), "names": names, "note": f"重复表头「{name}」已改名为 {'、'.join(names)}"}
        for name, names in groups.items()
        if len(names) > 1
    ]
    return renamed, duplicates


def read_source(text: str) -> SourceTable:
    """按 RFC 4180 读取；空行跳过，列数不足补空串，多余列记提示。"""
    cleaned = text.lstrip("\ufeff")
    if not cleaned.strip():
        raise DomainError("源 CSV 还是空的；请粘贴内容或选择文件")
    try:
        records: list[list[str]] = []
        line_numbers: list[int] = []
        for index, row in enumerate(csv.reader(io.StringIO(cleaned)), start=1):
            if any(cell.strip() for cell in row):
                records.append(row)
                line_numbers.append(index)
    except csv.Error as exc:
        raise DomainError(f"CSV 无法解析：{exc}") from exc
    if len(records) < 2:
        raise DomainError("源 CSV 至少需要一行表头和一行数据")
    headers, duplicates = _dedupe(records[0])
    rows: list[dict[str, str]] = []
    source_rows: list[int] = []
    notes: list[str] = []
    wide = 0
    for offset, record in zip(line_numbers[1:], records[1:], strict=True):
        if len(record) > len(headers):
            wide += 1
        padded = list(record[: len(headers)]) + [""] * max(0, len(headers) - len(record))
        rows.append(dict(zip(headers, padded, strict=True)))
        source_rows.append(offset)
    if wide:
        notes.append(f"{wide} 行的列数多于表头；多出的单元格已忽略")
    return SourceTable(headers=headers, rows=rows, source_rows=source_rows, duplicates=duplicates, notes=notes)


def csv_bytes(rows: list[list[str]], header: list[str]) -> str:
    """固定换行与列顺序，保证同一输入两次运行字节一致。"""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()


__all__ = ["SourceTable", "csv_bytes", "read_source"]

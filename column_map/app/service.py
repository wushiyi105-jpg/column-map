"""应用用例：建映射、保存新版本、试跑、全量运行与导出。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from column_map.domain.errors import DomainError
from column_map.domain.models import Rule, Schema
from column_map.domain.runner import execute, preview_text, rule_public, validate_rules
from column_map.domain.source import read_source
from column_map.domain.transform import TRANSFORMS
from column_map.ports.store import RevisionConflict, Store

_store: Store | None = None


def configure_store(value: Store) -> None:
    global _store
    _store = value


def get_store() -> Store:
    if _store is None:
        raise RuntimeError("store 尚未注入；先调用 configure_store()")
    return _store


def _schema(schema_id: str) -> Schema:
    store = get_store()
    loader = getattr(store, "get_schema_model", None)
    if loader is not None:
        schema = loader(schema_id)
        if schema is None:
            raise DomainError("目标表不存在")
        return schema
    data = store.get_schema(schema_id)
    if data is None:
        raise DomainError("目标表不存在")
    from column_map.domain.models import TargetField

    return Schema(
        id=data["id"],
        name=data["name"],
        description=data["description"],
        fields=tuple(TargetField(**field) for field in data["fields"]),
    )


def _rules(raw: list[dict[str, Any]]) -> list[Rule]:
    return [Rule(**item) for item in raw]


ALIASES: dict[str, tuple[str, ...]] = {
    "name": ("姓名", "名字", "客户姓名", "name", "contact"),
    "mobile": ("手机号", "手机", "电话", "联系电话", "mobile", "phone"),
    "birthday": ("生日", "出生日期", "birthday", "birth"),
    "province": ("省份", "省", "province"),
    "city": ("城市", "市", "city"),
    "amount_yuan": ("金额", "金额(分)", "金额（分）", "amount", "金额元"),
    "tier": ("等级", "客户等级", "级别", "tier", "level"),
    "order_id": ("订单号", "单号", "order", "order_id", "订单编号"),
    "order_date": ("下单时间", "下单日期", "日期", "date", "order_date"),
    "status": ("状态", "订单状态", "status"),
}


def suggest_rules(schema: Schema, headers: list[str]) -> list[Rule]:
    """按表头别名给一版可运行的初始映射；地址同时拆省/市，金额按列名判断分或元。"""
    lowered = {header: header.lower() for header in headers}
    used: set[str] = set()
    rules: list[Rule] = []
    address = next((h for h in headers if h in {"地址", "收货地址", "address"}), "")
    for field in schema.fields:
        if field.name in {"province", "city"} and address:
            index = 0 if field.name == "province" else 1
            rules.append(Rule(field.name, address, "split", {"sep": "-", "index": index, "strip": True}))
            used.add(address)
            continue
        candidate = ""
        aliases = {alias.lower() for alias in ALIASES.get(field.name, ())}
        if aliases:
            for header in headers:
                if header in used:
                    continue
                if header.lower() in aliases or lowered[header] in aliases:
                    candidate = header
                    break
        if not candidate:
            continue
        used.add(candidate)
        params: dict[str, Any]
        if field.kind == "date":
            transform, params = "date", {"format": "auto"}
        elif field.name == "amount_yuan":
            if "分" in candidate:
                transform, params = "unit", {"factor": "0.01", "decimals": 2}
            else:
                transform, params = "decimal", {"decimals": 2}
        else:
            transform, params = "trim", {}
        rules.append(Rule(field.name, candidate, transform, params))
    return rules


def mapping_view(mapping_id: str) -> dict[str, Any] | None:
    store = get_store()
    data = store.get_mapping(mapping_id)
    if data is None:
        return None
    schema = _schema(data["schema"]["id"]) if data.get("schema") else None
    rules = _rules(data["rules"])
    data["rule_views"] = [rule_public(rule, schema) for rule in rules]
    data["field_views"] = []
    if schema:
        mapped = {rule.target for rule in rules}
        for item in schema.fields:
            data["field_views"].append({**item.to_dict(), "mapped": item.name in mapped})
    data["transforms"] = [{"value": name, "label": label} for name, label in _transform_options()]
    return data


def _transform_options() -> list[tuple[str, str]]:
    from column_map.domain.transform import LABELS

    return [(name, LABELS[name]) for name in TRANSFORMS]


def dashboard() -> dict[str, Any]:
    store = get_store()
    mappings = [mapping_view(item["id"]) or item for item in store.list_mappings()]
    all_runs = store.list_runs(limit=200)
    totals = {
        "mapping_count": len(mappings),
        "run_count": len(all_runs),
        "rows": sum(run["row_count"] for run in all_runs),
        "pass": sum(run["pass_count"] for run in all_runs),
        "issues": sum(run["issue_count"] for run in all_runs),
    }
    return {"mappings": mappings, "runs": all_runs[:8], "totals": totals, "current": mappings[0] if mappings else None}


def create_mapping(name: str, schema_id: str, source_name: str, text: str) -> str:
    name = name.strip()[:120]
    if not name:
        raise DomainError("给这份映射起个名字，下次才知道用在哪张表")
    schema = _schema(schema_id)
    table = read_source(text)
    rules = suggest_rules(schema, table.headers)
    if not rules:
        raise DomainError("没有认出任何源列；请检查表头，或手工在编辑页选择")
    validate_rules(schema, table.headers, rules)
    return get_store().create_mapping(
        name=name,
        schema_id=schema_id,
        source_name=source_name or "粘贴的 CSV",
        headers=table.headers,
        sample_text=text,
        rules=rules,
        note="由表头别名建议生成，已人工确认后保存",
    )


def save_mapping(
    mapping_id: str,
    base_revision: int,
    *,
    name: str,
    rules: list[Rule],
    note: str,
    sample_text: str = "",
    source_name: str = "",
    headers: list[str] | None = None,
) -> int:
    data = get_store().get_mapping(mapping_id)
    if data is None:
        raise DomainError("映射不存在")
    schema = _schema(data["schema"]["id"])
    validate_rules(schema, headers or data["headers"], rules)
    clean_name = name.strip()[:120] or data["name"]
    return get_store().update_mapping(
        mapping_id,
        base_revision,
        name=clean_name,
        rules=rules,
        note=note.strip()[:240],
        sample_text=sample_text or None,
        source_name=source_name or None,
        headers=headers,
    )


def preview(mapping_id: str, text: str, limit: int = 5) -> dict[str, Any]:
    data = get_store().get_mapping(mapping_id)
    if data is None:
        raise DomainError("映射不存在")
    schema = _schema(data["schema"]["id"])
    rules = _rules(data["rules"])
    return preview_text(schema, rules, text, limit=limit)


def run_mapping(mapping_id: str, text: str, source_name: str = "") -> str:
    store = get_store()
    data = store.get_mapping(mapping_id)
    if data is None:
        raise DomainError("映射不存在")
    schema = _schema(data["schema"]["id"])
    rules = _rules(data["rules"])
    table = read_source(text)
    validate_rules(schema, table.headers, rules)
    result = execute(schema, table.headers, table.rows, table.source_rows, rules)
    run_id = f"run-{uuid4().hex[:10]}"
    store.create_run(
        run_id=run_id,
        mapping_id=mapping_id,
        mapping_revision=data["revision"],
        schema_id=schema.id,
        source_name=source_name or data["source_name"] or "粘贴的 CSV",
        source_text=text,
        source_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        row_count=result.total_rows,
        pass_count=result.pass_rows,
        issue_count=len(result.issues),
        issues=result.issues,
        output_csv=result.output_csv,
        output_sha256=result.output_sha256,
        created_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )
    return run_id


def run_view(run_id: str) -> dict[str, Any] | None:
    store = get_store()
    data = store.get_run(run_id)
    if data is None:
        return None
    schema = _schema(data["schema_id"]) if data.get("schema_id") else None
    rules = [Rule(**item) for item in data["rules"]]
    data["rule_views"] = [rule_public(rule, schema) for rule in rules]
    data["fields"] = [field.to_dict() for field in schema.fields] if schema else []
    data["rows"] = _output_rows(data.get("output_csv", ""), [f["name"] for f in data["fields"]])
    issue_targets = {}
    if schema:
        issue_targets = {field.name: field.label for field in schema.fields}
    for issue in data["issues"]:
        issue["target_label"] = issue_targets.get(issue["target"], issue["target"])
    return data


def _output_rows(csv_text: str, columns: list[str]) -> list[dict[str, str]]:
    if not csv_text:
        return []
    import csv as _csv
    import io

    reader = _csv.reader(io.StringIO(csv_text))
    rows = list(reader)
    return [dict(zip(columns, row, strict=False)) for row in rows[1:]]


def target_csv(run: dict[str, Any]) -> str:
    return "\ufeff" + str(run.get("output_csv", ""))


def errors_csv(run: dict[str, Any]) -> str:
    import csv as _csv
    import io

    buffer = io.StringIO()
    writer = _csv.writer(buffer, lineterminator="\n")
    writer.writerow(["行号", "目标字段", "错误码", "原始值", "说明"])
    for issue in run["issues"]:
        writer.writerow([issue["source_row"], issue["target"], issue["code"], issue["raw_value"], issue["message"]])
    return "\ufeff" + buffer.getvalue()


def recipe_json(run: dict[str, Any]) -> str:
    payload = {
        "product": "column-map",
        "version": "0.1.11",
        "mapping": {
            "id": run["mapping_id"],
            "name": run["mapping_name"],
            "revision": run["mapping_revision"],
        },
        "schema": run.get("schema"),
        "source": {
            "name": run["source_name"],
            "sha256": run["source_sha256"],
        },
        "rules": run["rules"],
        "run": {
            "id": run["id"],
            "created_at": run["created_at"],
            "row_count": run["row_count"],
            "pass_count": run["pass_count"],
            "issue_count": run["issue_count"],
            "output_sha256": run["output_sha256"],
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


__all__ = [
    "RevisionConflict",
    "configure_store",
    "create_mapping",
    "dashboard",
    "errors_csv",
    "mapping_view",
    "preview",
    "recipe_json",
    "run_mapping",
    "run_view",
    "save_mapping",
    "suggest_rules",
    "target_csv",
]


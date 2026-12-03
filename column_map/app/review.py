"""AI 映射运行复核：判断、解释、处置说明，以及读取工具结果的有限规划。

模型只读应用层整理过的运行摘要、问题行、规则快照和工具返回。行数、通过/问题行、
错误码和必填判定由领域层计算；工具不接受任意表名、路径、网络地址或未登记动作。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError

from column_map.domain.transform import describe
from column_map.ports.model_client import ModelClient, ModelError

MAX_STEPS = 5
MAX_TEXT = 6000
LIMITS = "只依据本次运行已计算的行号、字段、错误码与映射配方；不重读源表文件内容，不判断业务数据真实性，也不替代人工复核必填与转换结果。"
ALLOWED_TOOLS = {
    "run_context": "读取本次运行的映射、源表名、总行数、通过行、问题行和规则数；无参数。",
    "issues": "读取本次运行的问题行清单（行号、目标字段、错误码、原值和说明）；无参数。",
    "issue_context": "读取一条已登记问题的完整字段；参数只能是本次问题中的 row 与 target。",
    "mapping_basis": "读取本次配方的规则、必填字段和未覆盖必填项；无参数。",
}


class ReviewError(ValueError):
    """用户可读的复核失败；页面保留原运行记录并给重试/手工处理入口。"""


class Citation(BaseModel):
    source: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=160)
    value: str = Field(default="", max_length=240)


class Judgment(BaseModel):
    severity: Literal["none", "low", "medium", "high"]
    categories: list[str] = Field(default_factory=list, max_length=8)
    rationale: str = Field(min_length=1, max_length=2000)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainties: list[str] = Field(default_factory=list, max_length=8)


class Explanation(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    points: list[str] = Field(default_factory=list, max_length=8)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainty: str = Field(default="", max_length=600)


class Memo(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=MAX_TEXT)
    citations: list[Citation] = Field(default_factory=list, max_length=12)


class PlanDecision(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=600)


def _text(value: Any, limit: int = 240) -> str:
    return str(value if value is not None else "")[:limit]


def _issue_key(row: Any, target: Any) -> str:
    return f"{_text(row, 20)}:{_text(target, 60)}"


def _normalize_issues(record: dict[str, Any]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for item in record.get("issues") or []:
        issues.append(
            {
                "row": int(item.get("source_row") or 0),
                "target": _text(item.get("target"), 60),
                "code": _text(item.get("code"), 40),
                "message": _text(item.get("message"), 240),
                "raw_value": _text(item.get("raw_value"), 160),
                "target_label": _text(item.get("target_label"), 60),
            }
        )
    return issues


def _counts(issues: list[dict[str, Any]], record: dict[str, Any]) -> dict[str, Any]:
    rows = {item["row"] for item in issues}
    required_missing = [item for item in issues if item["code"] == "required_empty"]
    transform_errors = [item for item in issues if item["code"] != "required_empty"]
    return {
        "total_rows": int(record.get("row_count") or 0),
        "pass_rows": int(record.get("pass_count") or 0),
        "issue_rows": len(rows),
        "issue_entries": len(issues),
        "required_missing": len(required_missing),
        "transform_errors": len(transform_errors),
        "problems": len(issues),
    }


def _rule_views(record: dict[str, Any]) -> list[dict[str, Any]]:
    views: list[dict[str, Any]] = []
    for rule in record.get("rules") or []:
        transform = _text(rule.get("transform"), 40)
        params = rule.get("params") if isinstance(rule.get("params"), dict) else {}
        views.append(
            {
                "target": _text(rule.get("target"), 60),
                "source": _text(rule.get("source"), 60),
                "transform": transform,
                "describe": describe(transform, params),
            }
        )
    return views


def _required_fields(record: dict[str, Any]) -> list[dict[str, Any]]:
    schema = record.get("schema") or {}
    fields = schema.get("fields") if isinstance(schema, dict) else []
    fields = fields or []
    return [
        {
            "name": _text(item.get("name"), 60),
            "label": _text(item.get("label"), 60),
            "required": bool(item.get("required")),
        }
        for item in fields
        if item.get("required")
    ]


def build_context(record: dict[str, Any]) -> dict[str, Any]:
    """只发送复核所需的业务字段；源表全文、目标 CSV 全文、Key 和设置不进模型。"""
    issues = _normalize_issues(record)
    counts = _counts(issues, record)
    rules = _rule_views(record)
    required = _required_fields(record)
    covered = {rule["target"] for rule in rules}
    uncovered = [field for field in required if field["name"] not in covered]
    return {
        "run_id": _text(record.get("id"), 40),
        "mapping_id": _text(record.get("mapping_id"), 40),
        "mapping_name": _text(record.get("mapping_name"), 160),
        "mapping_revision": int(record.get("mapping_revision") or 1),
        "schema_name": _text(record.get("schema_name"), 120),
        "source": {
            "name": _text(record.get("source_name"), 240),
            "sha256": _text(record.get("source_sha256"), 80),
        },
        "issues": issues,
        "rules": rules,
        "required_fields": required,
        "uncovered_required": uncovered,
        "counts": counts,
        "allowed_tools": ALLOWED_TOOLS,
        "limits": LIMITS,
    }


def _tool_run_context(context: dict[str, Any]) -> dict[str, Any]:
    counts = context["counts"]
    return {
        "mapping_name": context["mapping_name"],
        "mapping_revision": context["mapping_revision"],
        "schema_name": context["schema_name"],
        "source": context["source"],
        "counts": counts,
        "rule_count": len(context["rules"]),
        "quick_summary": (
            f"共 {counts['total_rows']} 行：{counts['pass_rows']} 行整行通过，"
            f"{counts['issue_rows']} 行有问题，共 {counts['issue_entries']} 条问题。"
        ),
    }


def _tool_issues(context: dict[str, Any]) -> dict[str, Any]:
    issues = context["issues"]
    by_code: dict[str, int] = {}
    for item in issues:
        by_code[item["code"]] = by_code.get(item["code"], 0) + 1
    return {
        "items": issues,
        "count": len(issues),
        "by_code": by_code,
        "summary": f"{len(issues)} 条问题行记录" if issues else "本次运行没有问题行，全部通过校验",
    }


def _tool_issue_context(context: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    if set(args) - {"row", "target"}:
        raise ReviewError("issue_context 只接受 row 与 target 参数")
    try:
        row = int(args.get("row") or 0)
    except (TypeError, ValueError):
        raise ReviewError("issue_context 的 row 必须是本次问题行号") from None
    target = _text(args.get("target"), 60).strip()
    if not target:
        raise ReviewError("issue_context 需要本次问题中的 target")
    item = next(
        (issue for issue in context["issues"] if issue["row"] == row and issue["target"] == target),
        None,
    )
    if item is None:
        raise ReviewError("这条问题不在本次运行清单中，不能读取任意行或字段")
    meanings = {
        "required_empty": "必填字段为空：该行整行被挡住，未进入目标 CSV。",
        "date_invalid": "日期/时间无法按固定格式解析。",
        "enum_no_match": "取值不在已确认的枚举映射内。",
        "amount_invalid": "金额不是可换算的数值。",
    }
    return {
        "row": item["row"],
        "target": item["target"],
        "target_label": item["target_label"],
        "code": item["code"],
        "message": item["message"],
        "raw_value": item["raw_value"],
        "meaning": meanings.get(item["code"], "本次运行清单中的一条问题记录。"),
        "summary": f"第 {item['row']} 行 · {item['target_label'] or item['target']}：{item['code']}",
    }


def _tool_mapping_basis(context: dict[str, Any]) -> dict[str, Any]:
    counts = context["counts"]
    return {
        "rules": context["rules"],
        "required_fields": context["required_fields"],
        "uncovered_required": context["uncovered_required"],
        "safe_to_deliver": counts["problems"] == 0 and not context["uncovered_required"],
        "actions": [
            "必填缺失行先补源值或调整取值，再复跑；不要手工把空值塞进目标 CSV。",
            "转换问题核对源列格式、枚举映射或单位换算参数后复跑。",
            "未覆盖的必填字段先在映射里接线，否则后续行仍会被挡住。",
        ],
        "limits": LIMITS,
        "summary": (
            f"有 {counts['issue_entries']} 条问题；未逐条处理并复跑前，不建议把目标 CSV 当作可导入成品。"
            if counts["problems"]
            else f"{counts['total_rows']} 行全部通过；仍建议抽查导出文件后再交付。"
        ),
        "note": "行数、错误码和必填判定由领域层按本次运行计算；模型只解释和起草建议。",
    }


def execute_tool(name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    if name not in ALLOWED_TOOLS:
        raise ReviewError(f"未登记的工具：{name}")
    if not isinstance(args, dict):
        raise ReviewError("工具参数必须是对象")
    if name != "issue_context" and args:
        raise ReviewError(f"{name} 不接受参数")
    if name == "run_context":
        return _tool_run_context(context)
    if name == "issues":
        return _tool_issues(context)
    if name == "issue_context":
        return _tool_issue_context(context, args)
    if name == "mapping_basis":
        return _tool_mapping_basis(context)
    raise ReviewError(f"未登记的工具：{name}")


def _resolve_source(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    source: str,
) -> tuple[str, str] | None:
    source = source.strip()
    if source == "summary":
        return "运行摘要", context["mapping_name"]
    if source.startswith("metric:"):
        label = source.split(":", 1)[1]
        metric_map = {
            "总行数": "total_rows",
            "通过行": "pass_rows",
            "问题行": "issue_rows",
            "问题条数": "issue_entries",
            "必填缺失": "required_missing",
            "转换问题": "transform_errors",
        }
        key = metric_map.get(label)
        if key is None:
            return None
        return f"指标 · {label}", str(context["counts"][key])
    if source.startswith("issue:"):
        rest = source.split(":", 1)[1]
        if "." not in rest or ":" not in rest:
            return None
        head, field = rest.rsplit(".", 1)
        row_text, target = head.split(":", 1)
        try:
            row = int(row_text)
        except ValueError:
            return None
        item = next(
            (issue for issue in context["issues"] if issue["row"] == row and issue["target"] == target),
            None,
        )
        if item is None or field not in item:
            return None
        return f"问题 第{row}行 · {target}", str(item[field])
    if source.startswith("rule:"):
        target = source.split(":", 1)[1]
        rule = next((item for item in context["rules"] if item["target"] == target), None)
        if rule is None:
            return None
        return f"规则 · {rule['target']}", f"{rule['source']} → {rule['describe']}"
    if source.startswith("tool:"):
        try:
            step_no = int(source.split(":", 1)[1])
        except ValueError:
            return None
        step = next((item for item in history if int(item.get("step", 0)) == step_no), None)
        if step is None or step.get("error"):
            return None
        return f"工具 {step['tool']} 第 {step_no} 步", str(step.get("summary") or "")[:200]
    return None


def _normalize_citations(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    raw: list[Citation],
) -> tuple[list[dict[str, str]], list[str]]:
    citations: list[dict[str, str]] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for citation in raw:
        source = citation.source.strip()
        if not source or source in seen:
            continue
        resolved = _resolve_source(context, history, source)
        if resolved is None:
            dropped.append(source)
            continue
        label, value = resolved
        citations.append({"source": source, "label": label, "value": value})
        seen.add(source)
    return citations, dropped


SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _parse_judgment(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        judgment = Judgment.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型判断字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, judgment.citations)
    counts = context["counts"]
    floor = "high" if counts["problems"] else "none"
    severity: str = judgment.severity
    if SEVERITY_RANK[severity] < SEVERITY_RANK[floor]:
        severity = floor
    uncertainties = [str(item)[:400] for item in judgment.uncertainties] + [f"来源未定位：{item}" for item in dropped]
    if counts["problems"]:
        note = f"本次仍有 {counts['issue_entries']} 条问题、{counts['issue_rows']} 行被挡住，未全部通过校验"
        if not any("问题" in item for item in uncertainties):
            uncertainties.append(note)
    if not any("业务数据" in item or "源表文件" in item for item in uncertainties):
        uncertainties.append(LIMITS)
    return {
        "severity": severity,
        "categories": [str(item)[:60] for item in judgment.categories],
        "rationale": judgment.rationale,
        "citations": citations,
        "uncertainties": uncertainties,
    }


def _parse_explanation(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        explanation = Explanation.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型解释字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, explanation.citations)
    counts = context["counts"]
    fact = (
        f"领域层结果：共 {counts['total_rows']} 行，{counts['pass_rows']} 行整行通过，"
        f"{counts['issue_rows']} 行有问题，共 {counts['issue_entries']} 条问题。"
    )
    points = [fact] + [str(item)[:500] for item in explanation.points]
    uncertainty = explanation.uncertainty
    if dropped:
        uncertainty = (uncertainty + "；" if uncertainty else "") + f"来源未定位：{', '.join(dropped)}"
    if not uncertainty:
        uncertainty = LIMITS
    return {
        "summary": explanation.summary,
        "points": points,
        "citations": citations,
        "uncertainty": uncertainty,
    }


def _parse_memo(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        memo = Memo.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型生成字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, memo.citations)
    body = memo.body.strip()
    if not body:
        raise ReviewError("模型没有生成可保存的处置说明")
    counts = context["counts"]
    pending_notice = ""
    if counts["problems"]:
        pending_notice = (
            f"待核实：本次仍有 {counts['issue_entries']} 条问题、{counts['issue_rows']} 行被挡住；"
            "未逐条处理并复跑前，不要把目标 CSV 当作可导入成品。"
        )
        if pending_notice not in body:
            body = (body[: MAX_TEXT - len(pending_notice) - 2].rstrip() + "\n\n" + pending_notice).strip()
    boundary = f"核验边界：{LIMITS}"
    if boundary not in body:
        body = (body[: MAX_TEXT - len(boundary) - 2].rstrip() + "\n\n" + boundary).strip()
    return {
        "title": memo.title,
        "body": body,
        "citations": citations,
        "dropped_sources": dropped,
        "pending_notice": pending_notice,
        "saved_at": "",
        "edited_at": "",
    }


def run_review(
    record: dict[str, Any], client: ModelClient, model_label: str = "", tool_executor: Callable[..., Any] | None = None
) -> dict[str, Any]:
    tool_call = tool_executor or execute_tool

    context = build_context(record)
    first = tool_call("run_context", {}, context)
    history: list[dict[str, Any]] = [
        {
            "step": 1,
            "tool": "run_context",
            "args": {},
            "summary": first["quick_summary"],
            "result": first,
        }
    ]
    stop_reason = "step_limit"
    for step_no in range(2, MAX_STEPS + 1):
        try:
            raw = client.plan_trace(context, history)
            decision = PlanDecision.model_validate(raw)
        except ModelError:
            raise
        except ValidationError:
            stop_reason = "invalid_action"
            break
        if decision.action == "finish":
            stop_reason = "finished"
            history.append(
                {
                    "step": step_no,
                    "tool": "finish",
                    "args": {},
                    "summary": decision.reason or "模型判断资料已足够，结束规划",
                    "result": {},
                }
            )
            break
        key = (decision.action, json.dumps(decision.args, ensure_ascii=False, sort_keys=True))
        if any(
            item["tool"] == decision.action
            and json.dumps(item.get("args", {}), ensure_ascii=False, sort_keys=True) == key[1]
            for item in history
        ):
            stop_reason = "duplicate_action"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": "重复调用同一工具和参数，已停止",
                    "summary": "重复动作，已停止",
                }
            )
            break
        try:
            tool_result = tool_call(decision.action, decision.args, context)
        except ReviewError as exc:
            stop_reason = "tool_error"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": str(exc),
                    "summary": f"工具失败：{exc}",
                }
            )
            continue
        history.append(
            {
                "step": step_no,
                "tool": decision.action,
                "args": decision.args,
                "summary": str(tool_result.get("summary") or "工具返回结果"),
                "result": tool_result,
            }
        )
        stop_reason = "max_steps"
    if stop_reason == "step_limit":
        stop_reason = "max_steps"

    judgment = _parse_judgment(client.judge_trace(context, history), context, history)
    explanation = _parse_explanation(client.explain_trace(context, history, judgment), context, history)
    memo = _parse_memo(client.generate_memo(context, history, judgment, explanation), context, history)
    severity_label = {
        "none": "无风险",
        "low": "低风险",
        "medium": "中风险",
        "high": "高风险",
    }.get(judgment["severity"], judgment["severity"])
    counts = context["counts"]
    return {
        "mode": "column-review",
        "source_run_id": context["run_id"],
        "source": context["source"],
        "title": f"映射运行复核 · {context['mapping_name']}",
        "status": "issues" if counts["problems"] else "clean",
        "status_label": "存在问题行" if counts["problems"] else "全部通过",
        "revision": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model_label": model_label,
        "sent_scope": {
            "fields": "运行 ID、映射名与版本、源表名与 SHA、总行数、通过/问题行、问题清单、规则快照和工具返回",
            "excluded": "源表全文、目标 CSV 全文、上传原文件、模型 Key、设置和原始表单",
        },
        "judgment": judgment,
        "explanation": explanation,
        "memo": memo,
        "tool_trace": history,
        "stop_reason": stop_reason,
        "severity_label": severity_label,
        "counts": counts,
        "summary": f"{severity_label} · {judgment['rationale'][:80]}",
    }


def review_markdown(review: dict[str, Any]) -> str:
    result = review.get("result") or review
    memo = result.get("memo") or {}
    judgment = result.get("judgment") or {}
    explanation = result.get("explanation") or {}
    lines = [
        f"# {memo.get('title', '映射运行处置说明')}",
        "",
        f"- 源运行：{result.get('source_run_id', '')}",
        f"- 映射：{(result.get('source') or {}).get('name', '')}",
        f"- 判断：{result.get('severity_label', '')}",
        f"- 运行状态：{result.get('status_label', '')}",
        "",
        "## 判断",
        "",
        str(judgment.get("rationale", "")),
        "",
    ]
    for item in judgment.get("uncertainties", []):
        lines.append(f"- 待核实：{item}")
    lines += ["", "### 判断引用", ""]
    for item in judgment.get("citations", []):
        lines.append(f"- `{item['source']}` · {item['label']}：{item['value']}")
    lines += ["", "## 解释", "", str(explanation.get("summary", "")), ""]
    for item in explanation.get("points", []):
        lines.append(f"- {item}")
    if explanation.get("uncertainty"):
        lines += ["", f"待核实：{explanation['uncertainty']}"]
    lines += ["", "## 工具轨迹", "", "| 步 | 工具 | 返回摘要 | 错误 |", "| --- | --- | --- | --- |"]
    for step in result.get("tool_trace", []):
        lines.append(
            f"| {step.get('step', '')} | `{step.get('tool', '')}` | "
            f"{str(step.get('summary', '')).replace('|', '/')} | {str(step.get('error', '') or '').replace('|', '/')} |"
        )
    lines += ["", "## 映射运行处置说明", "", str(memo.get("body", "")), ""]
    if memo.get("edited_at"):
        lines.append(f"最后编辑：{memo['edited_at']}")
    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "ALLOWED_TOOLS",
    "Citation",
    "Explanation",
    "Judgment",
    "Memo",
    "PlanDecision",
    "ReviewError",
    "build_context",
    "execute_tool",
    "review_markdown",
    "run_review",
]

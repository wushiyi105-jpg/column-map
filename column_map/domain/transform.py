"""白名单转换：日期、枚举、单位、拆分与基础清洗；不执行用户提交的代码。

每种转换只接受声明过的参数，非法参数在保存映射时就被拒绝。
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from .errors import DomainError, TransformError

TRANSFORMS: tuple[str, ...] = (
    "trim",
    "upper",
    "lower",
    "date",
    "datetime",
    "int",
    "decimal",
    "unit",
    "enum",
    "split",
)

LABELS = {
    "trim": "去空格",
    "upper": "转大写",
    "lower": "转小写",
    "date": "日期",
    "datetime": "日期时间",
    "int": "整数",
    "decimal": "小数",
    "unit": "单位换算",
    "enum": "枚举映射",
    "split": "拆分取值",
}

PARAM_KEYS: dict[str, tuple[str, ...]] = {
    "trim": (),
    "upper": (),
    "lower": (),
    "date": ("format",),
    "datetime": ("format",),
    "int": (),
    "decimal": ("decimals",),
    "unit": ("factor", "decimals"),
    "enum": ("map",),
    "split": ("sep", "index", "strip"),
}

DATE_FORMATS = {
    "ymd": ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"),
    "mdy": ("%m/%d/%Y", "%m-%d-%Y"),
    "dmy": ("%d/%m/%Y", "%d-%m-%Y"),
}

_DATE_ONLY = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")
_DATE_TIME = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?$")
_SLASH_DMY = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$")


def _split_params(raw: str) -> dict[str, str]:
    params: dict[str, str] = {}
    for chunk in raw.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "=" not in chunk:
            raise DomainError(f"参数应为 key=value：{chunk}")
        key, value = chunk.split("=", 1)
        params[key.strip()] = value.strip()
    return params


def parse_params(transform: str, raw: str) -> dict[str, Any]:
    """把页面上的 `format=auto; sep=-` 解析成可存档的参数。"""
    if transform not in PARAM_KEYS:
        raise DomainError(f"不支持的转换：{transform}")
    params = _split_params(raw or "")
    unknown = set(params) - set(PARAM_KEYS[transform])
    if unknown:
        raise DomainError(f"{LABELS[transform]} 不接受参数：{'、'.join(sorted(unknown))}")
    if transform in ("date", "datetime"):
        fmt = params.get("format", "auto")
        if fmt not in {"auto", "ymd", "mdy", "dmy"}:
            raise DomainError("日期格式只能是 auto、ymd、mdy 或 dmy")
        return {"format": fmt}
    if transform == "unit":
        factor = params.get("factor", "0.01")
        try:
            Decimal(factor)
        except InvalidOperation as exc:
            raise DomainError("单位换算的 factor 必须是数字") from exc
        return {"factor": factor, "decimals": _decimals(params.get("decimals", "2"))}
    if transform == "decimal":
        return {"decimals": _decimals(params.get("decimals", "2"))}
    if transform == "enum":
        raw_map = params.get("map", "")
        if not raw_map:
            raise DomainError("枚举映射需要 map=原值:目标值|原值:目标值")
        mapping: dict[str, str] = {}
        for pair in raw_map.split("|"):
            pair = pair.strip()
            if not pair:
                continue
            if ":" not in pair:
                raise DomainError(f"枚举项应为 原值:目标值：{pair}")
            key, value = pair.split(":", 1)
            mapping[key.strip()] = value.strip()
        if not mapping:
            raise DomainError("枚举映射没有有效项")
        return {"map": mapping}
    if transform == "split":
        sep = params.get("sep", "-")
        if sep == "":
            raise DomainError("拆分取值需要非空分隔符")
        try:
            index = int(params.get("index", "0"))
        except ValueError as exc:
            raise DomainError("拆分取值的 index 必须是整数") from exc
        if index < 0:
            raise DomainError("拆分取值的 index 不能为负数")
        strip = params.get("strip", "true").lower() != "false"
        return {"sep": sep, "index": index, "strip": strip}
    return {}


def _decimals(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise DomainError("小数位必须是整数") from exc
    if not 0 <= value <= 6:
        raise DomainError("小数位需在 0–6 之间")
    return value


def format_params(rule_transform: str, params: dict[str, Any]) -> str:
    """把存档参数还原成编辑框里的 `key=value; key=value`，不丢用户写过的设置。"""
    if rule_transform in ("date", "datetime"):
        return f"format={params.get('format', 'auto')}"
    if rule_transform == "unit":
        return f"factor={params.get('factor', '0.01')}; decimals={params.get('decimals', 2)}"
    if rule_transform == "decimal":
        return f"decimals={params.get('decimals', 2)}"
    if rule_transform == "enum":
        return "map=" + "|".join(f"{key}:{value}" for key, value in params.get("map", {}).items())
    if rule_transform == "split":
        strip = "true" if params.get("strip", True) else "false"
        return f"sep={params.get('sep', '-')}; index={params.get('index', 0)}; strip={strip}"
    return ""


def describe(rule_transform: str, params: dict[str, Any]) -> str:
    label = LABELS.get(rule_transform, rule_transform)
    if rule_transform in ("date", "datetime"):
        return f"{label}（{params.get('format', 'auto')}）"
    if rule_transform == "unit":
        return f"{label}（×{params.get('factor')}，{params.get('decimals')} 位）"
    if rule_transform == "decimal":
        return f"{label}（{params.get('decimals')} 位）"
    if rule_transform == "enum":
        pairs = "、".join(f"{k}→{v}" for k, v in list(params.get("map", {}).items())[:3])
        more = "…" if len(params.get("map", {})) > 3 else ""
        return f"{label}（{pairs}{more}）"
    if rule_transform == "split":
        return f"{label}（分隔 {params.get('sep')}，第 {int(params.get('index', 0)) + 1} 段）"
    return label


def _to_date(value: str, fmt: str) -> str:
    raw = value.strip()
    if not raw:
        raise TransformError("date_empty", "日期为空")
    if fmt == "auto" and re.fullmatch(r"\d{8}", raw):
        try:
            return datetime(int(raw[:4]), int(raw[4:6]), int(raw[6:])).strftime("%Y-%m-%d")
        except ValueError as exc:
            raise TransformError("date_invalid", f"日期不存在：{raw}") from exc
    if fmt == "auto":
        match = _DATE_ONLY.match(raw)
        if match:
            year, month, day = (int(part) for part in match.groups())
            try:
                return datetime(year, month, day).strftime("%Y-%m-%d")
            except ValueError as exc:
                raise TransformError("date_invalid", f"日期不存在：{raw}") from exc
        slash = _SLASH_DMY.match(raw)
        if slash:
            first, second, year = (int(part) for part in slash.groups())
            possibilities = []
            for month, day in {(first, second), (second, first)}:
                try:
                    possibilities.append(datetime(year, month, day).strftime("%Y-%m-%d"))
                except ValueError:
                    continue
            unique = sorted(set(possibilities))
            if len(unique) == 1:
                return unique[0]
            if len(unique) > 1:
                raise TransformError(
                    "date_ambiguous",
                    f"日期有歧义：{raw}；在映射里把格式设为 mdy 或 dmy",
                )
            raise TransformError("date_invalid", f"日期不存在：{raw}")
        raise TransformError("date_format", f"日期格式不认识：{raw}；可用 YYYY-MM-DD、YYYY/MM/DD 或设置 mdy/dmy")
    for pattern in DATE_FORMATS[fmt]:
        try:
            return datetime.strptime(raw, pattern).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise TransformError("date_format", f"按 {fmt} 无法识别：{raw}")


def _to_datetime(value: str, fmt: str) -> str:
    raw = value.strip()
    if not raw:
        raise TransformError("datetime_empty", "日期时间为空")
    match = _DATE_TIME.match(raw)
    if match:
        year, month, day, hour, minute, second = match.groups()
        try:
            moment = datetime(int(year), int(month), int(day), int(hour), int(minute), int(second or 0))
        except ValueError as exc:
            raise TransformError("datetime_invalid", f"日期时间不存在：{raw}") from exc
        return moment.strftime("%Y-%m-%d %H:%M")
    if fmt == "auto" and not _SLASH_DMY.match(raw):
        return _to_date(raw, "auto")
    if fmt in {"ymd", "mdy", "dmy"}:
        for pattern in DATE_FORMATS[fmt]:
            try:
                return datetime.strptime(raw, pattern).strftime("%Y-%m-%d 00:00")
            except ValueError:
                continue
    raise TransformError("datetime_format", f"日期时间格式不认识：{raw}")


def _to_int(value: str) -> str:
    raw = value.strip().replace(",", "").replace("，", "")
    if not raw:
        raise TransformError("int_empty", "整数值为空")
    try:
        return str(int(raw))
    except ValueError as exc:
        raise TransformError("int_invalid", f"不是整数：{value.strip()}") from exc


def _to_decimal(value: str, decimals: int) -> str:
    raw = value.strip().replace(",", "").replace("，", "").replace("¥", "").replace("￥", "")
    if not raw:
        raise TransformError("decimal_empty", "数值为空")
    try:
        number = Decimal(raw)
    except InvalidOperation as exc:
        raise TransformError("decimal_invalid", f"不是数字：{value.strip()}") from exc
    quant = Decimal(1).scaleb(-decimals)
    try:
        return f"{number.quantize(quant, rounding=ROUND_HALF_UP):.{decimals}f}"
    except InvalidOperation as exc:
        raise TransformError("decimal_range", f"数值超出可处理范围：{value.strip()}") from exc


def _to_unit(value: str, factor: str, decimals: int) -> str:
    raw = value.strip().replace(",", "").replace("，", "").replace("¥", "").replace("￥", "")
    if not raw:
        raise TransformError("unit_empty", "换算数值为空")
    try:
        number = Decimal(raw) * Decimal(factor)
    except InvalidOperation as exc:
        raise TransformError("unit_invalid", f"不是数字：{value.strip()}") from exc
    quant = Decimal(1).scaleb(-decimals)
    try:
        return f"{number.quantize(quant, rounding=ROUND_HALF_UP):.{decimals}f}"
    except InvalidOperation as exc:
        raise TransformError("unit_range", f"数值超出可处理范围：{value.strip()}") from exc


def _to_enum(value: str, mapping: dict[str, str]) -> str:
    raw = value.strip()
    if not raw:
        raise TransformError("enum_empty", "枚举值为空")
    if raw not in mapping:
        known = "、".join(list(mapping)[:4])
        raise TransformError("enum_unknown", f"枚举值不在映射表：{raw}（已知 {known}）")
    return mapping[raw]


def apply_transform(transform: str, params: dict[str, Any], value: str) -> str:
    """执行一个白名单转换；失败抛 TransformError。"""
    if transform == "trim":
        return value.strip()
    if transform == "upper":
        return value.strip().upper()
    if transform == "lower":
        return value.strip().lower()
    if transform == "date":
        return _to_date(value, str(params.get("format", "auto")))
    if transform == "datetime":
        return _to_datetime(value, str(params.get("format", "auto")))
    if transform == "int":
        return _to_int(value)
    if transform == "decimal":
        return _to_decimal(value, int(params.get("decimals", 2)))
    if transform == "unit":
        return _to_unit(value, str(params.get("factor", "0.01")), int(params.get("decimals", 2)))
    if transform == "enum":
        return _to_enum(value, dict(params.get("map", {})))
    if transform == "split":
        raw = value.strip()
        if not raw:
            raise TransformError("split_empty", "拆分数值为空")
        parts = raw.split(str(params.get("sep", "-")))
        index = int(params.get("index", 0))
        if index >= len(parts):
            raise TransformError("split_range", f"按「{params.get('sep')}」拆分后没有第 {index + 1} 段")
        part = parts[index]
        return part.strip() if params.get("strip", True) else part
    raise TransformError("transform_unknown", f"不支持的转换：{transform}")


__all__ = [
    "LABELS",
    "PARAM_KEYS",
    "TRANSFORMS",
    "apply_transform",
    "describe",
    "parse_params",
]

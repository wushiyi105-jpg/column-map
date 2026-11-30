"""产品配置：文案、样例、主题和 AI 允许的字段只在配置里改。"""

from typing import Any

from column_map.seed import CONTACTS_SOURCE

PRODUCT: dict[str, Any] = {
    "name": "Column Map",
    "scope": "local",
    "slug": "column-map",
    "pkg": "column_map",
    "cn": "列映射",
    "kicker": "源列 → 转换 → 目标列",
    "headline": "同一张表，换个格式，还是一次转对。",
    "headline_lines": ["同一张表，", "换个格式，", "还是一次转对。"],
    "deck": "把源列到目标列的对应关系保存成可重跑的配方；日期、枚举、单位和拆分只走固定函数，错误行精确到原表行号与字段。",
    "action": "试跑这份映射",
    "steps": ["传源 CSV", "接好源列与目标列", "试跑几行", "导出目标 CSV 和错误行"],
    "theme": {
        "bg": "#eef1f5",
        "surface": "#ffffff",
        "ink": "#1b2430",
        "muted": "#5d6b7b",
        "line": "#ccd6e0",
        "accent": "#1f4e79",
        "accent2": "#0f766e",
        "radius": "4px",
        "font": "system-ui, -apple-system, 'Segoe UI', sans-serif",
        "serif": "'Iowan Old Style', Georgia, serif",
    },
    "layout": "wiring",
    "sample_text": CONTACTS_SOURCE,
    "ai_fields": [
        {"name": "name", "label": "姓名源列", "hint": "例如 姓名"},
        {"name": "mobile", "label": "手机号源列", "hint": "例如 电话"},
        {"name": "birthday", "label": "生日源列", "hint": "例如 生日"},
        {"name": "province", "label": "省份来源列", "hint": "通常与城市同列"},
        {"name": "city", "label": "城市来源列", "hint": "通常与省份同列"},
        {"name": "amount_yuan", "label": "金额源列", "hint": "例如 金额"},
        {"name": "tier", "label": "等级源列", "hint": "例如 等级"},
        {"name": "date_format", "label": "日期格式", "hint": "auto / ymd / mdy / dmy"},
        {"name": "amount_unit", "label": "金额单位", "hint": "元 或 分"},
    ],
}

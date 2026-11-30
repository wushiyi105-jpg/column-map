"""内置样例：两套目标表、两套真实可复算的源表，覆盖重复表头、混合日期与必填空缺。"""

from __future__ import annotations

from typing import Any

SEED_SCHEMAS: list[dict[str, Any]] = [
    {
        "id": "s-contacts",
        "name": "联系人导入（CRM）",
        "description": "客户主表：姓名、手机号、生日、省市、金额与等级。",
        "fields": [
            {"name": "name", "label": "姓名", "required": True, "kind": "text", "hint": "客户姓名"},
            {"name": "mobile", "label": "手机号", "required": True, "kind": "text", "hint": "11 位手机号"},
            {"name": "birthday", "label": "生日", "required": True, "kind": "date", "hint": "YYYY-MM-DD"},
            {"name": "province", "label": "省份", "required": False, "kind": "text", "hint": "从地址拆出"},
            {"name": "city", "label": "城市", "required": False, "kind": "text", "hint": "从地址拆出"},
            {"name": "amount_yuan", "label": "金额（元）", "required": False, "kind": "decimal", "hint": "源表按分"},
            {"name": "tier", "label": "客户等级", "required": False, "kind": "text", "hint": "金卡/银卡/普通"},
        ],
    },
    {
        "id": "s-orders",
        "name": "订单导出（财务）",
        "description": "订单流水：单号、下单时间、金额与状态。",
        "fields": [
            {"name": "order_id", "label": "订单号", "required": True, "kind": "text", "hint": "唯一订单号"},
            {"name": "order_date", "label": "下单时间", "required": False, "kind": "date", "hint": "到分钟"},
            {"name": "amount_yuan", "label": "金额（元）", "required": False, "kind": "decimal", "hint": "源表按分"},
            {"name": "status", "label": "状态", "required": False, "kind": "text", "hint": "英文状态码"},
        ],
    },
]

CONTACTS_SOURCE = """姓名,电话,电话,生日,地址,金额,等级
张三,13800000001,028-88880001,2026/01/02,四川省-成都市-武侯区,128000,金卡
李四,13800000002,028-88880002,2026-03-04,重庆市-渝中区-解放碑,99900,银卡
王五,,028-88880003,05/06/2026,四川省-绵阳市-涪城区,45000,普通
赵六,13800000004,028-88880004,2026-13-40,四川省-成都市-锦江区,88000,金卡
钱七,13800000005,028-88880005,2026.07.08,重庆市-江北区-观音桥,12000,普通
孙八,13800000006,028-88880006,2026/09/10,北京市-朝阳区-望京,156000,钻石
周九,13800000007,028-88880007,2026-11-12,四川省-德阳市-旌阳区,-3000,普通
吴十,13800000008,028-88880008,2026/02/03,重庆市-南岸区-南坪,66000,银卡
郑一,13800000009,028-88880009,2026-04-05,四川省-宜宾市-翠屏区,abc00,普通
冯二,13800000010,028-88880010,2026/06/07,贵州省-贵阳市-南明区,72000,普通
陈三,13800000011,028-88880011,2026-08-09,四川省-成都市-青羊区,,金卡
褚四,,028-88880012,2026/10/11,重庆市-九龙坡区-杨家坪,33000,银卡
"""

ORDERS_SOURCE = """订单号,下单时间,金额(分),状态
SO-2601,2026-11-01 10:20,259900,已付款
SO-2602,2026/11/02,88000,待发货
SO-2603,2026-11-03,abc,已付款
SO-2604,2026-11-04,15900,已取消
"""

SEED_MAPPINGS: list[dict[str, Any]] = [
    {
        "id": "m-contacts",
        "name": "联系人导入 · 每月 CRM",
        "schema_id": "s-contacts",
        "source_name": "contacts-2611.csv",
        "sample_text": CONTACTS_SOURCE,
        "note": "首版映射：手机号取第一列电话，地址拆省/市，金额由分换算为元。",
        "rules": [
            {"target": "name", "source": "姓名", "transform": "trim", "params": {}},
            {"target": "mobile", "source": "电话", "transform": "trim", "params": {}},
            {"target": "birthday", "source": "生日", "transform": "date", "params": {"format": "auto"}},
            {"target": "province", "source": "地址", "transform": "split", "params": {"sep": "-", "index": 0, "strip": True}},
            {"target": "city", "source": "地址", "transform": "split", "params": {"sep": "-", "index": 1, "strip": True}},
            {"target": "amount_yuan", "source": "金额", "transform": "unit", "params": {"factor": "0.01", "decimals": 2}},
            {"target": "tier", "source": "等级", "transform": "enum", "params": {"map": {"金卡": "A", "银卡": "B", "普通": "C"}}},
        ],
    },
    {
        "id": "m-orders",
        "name": "订单导出 · 财务月结",
        "schema_id": "s-orders",
        "source_name": "orders-2611.csv",
        "sample_text": ORDERS_SOURCE,
        "note": "下单时间去到分钟，金额由分换算为元，状态转英文码。",
        "rules": [
            {"target": "order_id", "source": "订单号", "transform": "trim", "params": {}},
            {"target": "order_date", "source": "下单时间", "transform": "datetime", "params": {"format": "auto"}},
            {"target": "amount_yuan", "source": "金额(分)", "transform": "unit", "params": {"factor": "0.01", "decimals": 2}},
            {
                "target": "status",
                "source": "状态",
                "transform": "enum",
                "params": {"map": {"已付款": "paid", "待发货": "pending", "已取消": "cancelled"}},
            },
        ],
    },
]

SEED_RUNS: list[dict[str, Any]] = [
    {"id": "run-261130-a", "mapping_id": "m-contacts", "created_at": "2026-11-30T02:10:00+00:00"},
    {"id": "run-261130-b", "mapping_id": "m-orders", "created_at": "2026-11-30T02:12:00+00:00"},
]

__all__ = ["CONTACTS_SOURCE", "ORDERS_SOURCE", "SEED_MAPPINGS", "SEED_RUNS", "SEED_SCHEMAS"]

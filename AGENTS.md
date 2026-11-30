# AGENTS

本仓遵守 `docs/PRODUCT_STANDARD.md`（《新项目立项与商用交付标准 v1.3》）。

- 业务规则只在 `domain/` 的纯函数：`source.read_source` 保留原表行号，`transform` 只做白名单转换，`runner` 统一全量与试跑判定。
- Web、CLI、导出共用 `app/service`；页面不自行计算通过/问题。
- 映射保存必须带 `base_revision`，版本不一致返回 409；运行固定写入当时的 `mapping_revision` 与源表/输出 SHA。
- 助手只给字段候选，用户确认后走原编辑表单；不把模型输出直接写正式映射。
- 第三方参考只记思路，不复制代码、历史或整套界面。
- 提交前：`uv run ruff check .`、`uv run mypy column_map`、`uv run pytest -q --cov=column_map --cov-fail-under=75`、`uv run python scripts/check_migrations.py`。
- 发布前：`uv run python scripts/export_examples.py` 与 `uv run python scripts/capture_ui.py`，确认 `examples/` 与 `assets/` 已更新。

# 参考记录

本仓从自家空仓起步，没有 fork、没有导入上游历史、没有复制第三方整套代码或界面。参考只用于确认任务结构和工程组织，规则、模板、CSS 与导出均为本仓独立实现。

## 1. OpenRefine · 列操作、预览与可追溯

- 项目：https://github.com/OpenRefine/OpenRefine
- 许可：BSD-3-Clause。
- 查阅时间：2026-11-30；阅读公开 README、功能说明与列编辑/转换相关文档，不复制源码。
- 借鉴：把「列」当成一等对象；先在小样本上预览转换，再批量执行；每次操作应能回到原表行。
- 本仓实现：`TargetField / Rule / Schema` 自有模型；`domain/transform.py` 只提供固定转换；`preview_text` 与 `execute` 共用单元格判定；`row_issues` 保留原表行号。没有采用 OpenRefine 的表达式语言或 GREL，避免执行任意代码。

## 2. FastAPI 官方全栈模板 · 工程结构

- 仓库：https://github.com/fastapi/full-stack-fastapi-template
- 许可：MIT。
- 查阅位置：`backend/app/api/`、`backend/app/tests/`、`.github/workflows/`（默认分支公开快照）。
- 借鉴：路由只装配输入、用例承接业务、CI 锁依赖后跑检查。
- 本仓实现：`domain/app/ports/adapters/iface` 分层，临时 SQLite 测试，`uv sync --locked`，同提交 JUnit 与覆盖率门槛。

## 3. Alembic 官方文档 · 迁移与版本表

- 文档：https://alembic.sqlalchemy.org/
- 许可：MIT（Alembic 本身）。
- 查阅时间：2026-11-30；阅读 `stamp`、`upgrade` 与多数据库 URL 配置章节。
- 借鉴：已有库先 `stamp` 基线再升级；迁移脚本只前进，不改已发布版本。
- 本仓实现：`init_db()` 检测旧 `records` 库且无版本号时先 stamp `0001`，再升级到 `0002`；`scripts/check_migrations.py` 覆盖空库、带版本旧库、不带版本旧库。

## 依赖许可

FastAPI（MIT）、Uvicorn（BSD-3-Clause）、Jinja2（BSD-3-Clause）、SQLAlchemy（MIT）、Alembic（MIT）、Pydantic（MIT）、Typer（MIT）、python-multipart（Apache-2.0）、cryptography（Apache-2.0 / BSD-3-Clause）。开发依赖 pytest、pytest-cov、ruff、mypy、Playwright、Pillow 均为 MIT / Apache-2.0 系许可证。无第三方图片、字体或数据集，界面使用系统字体。

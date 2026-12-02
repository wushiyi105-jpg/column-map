# Column Map

**列映射工作台：源列接目标列，固定转换，试跑几行，错误精确到原表行号。**

同一张联系人表，这次进 CRM，下次进财务系统；字段名、日期格式、金额单位、地址结构都不太一样。Column Map 把「哪个源列、经过什么转换、落到哪个目标字段」保存成一份有版本的配方，下次换文件还能重跑，并且能解释每个被挡住的值为什么被挡住。

## 真实样例（不是效果图）

内置联系人样表 12 行，表头故意重复一次「电话」，日期混用 `2026/01/02`、`2026-03-04`、`05/06/2026`，还包含非法日期、未知枚举、空手机号和按分计的金额。运行结果：

| 指标 | 数值 |
| --- | --- |
| 源表数据行 | 12 |
| 进入目标表 | 7 |
| 有问题行 | 5 |
| 问题条数 | 6 |
| 输出 SHA-256 | `3888ccd6b39e2c2650ea9269d57f80cc1f3d710a486b192b11121bd1cae41ff9` |

问题行分别是第 4 行（生日歧义 + 手机号空）、第 5 行（非法日期）、第 7 行（枚举未知）、第 10 行（金额非数字）、第 13 行（手机号空）。行号是原 CSV 行号，表头算第 1 行。

同样的源文本 + 同样的 mapping revision，连续跑两次输出 SHA 相同；`examples/determinism.json` 记录了这条核对。

## 跑起来

```powershell
uv sync --locked
uv run python -m column_map demo          # 打印种子运行与问题行
uv run python -m column_map doctor        # 数据库、种子、模型配置自检
uv run python -m column_map web --port 8000
```

打开 `http://127.0.0.1:8000`。数据库默认 `data/column-map.db`，可用 `COLUMN_MAP_DB` 覆盖；设置默认 `data/settings.json`，可用 `COLUMN_MAP_SETTINGS` 覆盖。模型 Key 用 `COLUMN_MAP_SECRET`（Fernet key）或本地 `data/.settings.key` 加密。

## 工作台流程

1. **我的映射**：列出每份配方、目标表、当前 revision 和最近运行的通过/问题数。
2. **编辑映射**：源列与目标列并排，中间是固定转换和参数；同一源列可以接多个目标（地址拆省/市），必填字段不接会被拦下。
3. **试跑几行**：只读前 5 行，逐单元格显示「能过」或具体错误；仍走与全量运行相同的转换函数。
4. **运行预览 / 错误行详情**：目标 CSV 只含通过行；错误行按原表行号分组，直接指出目标字段、错误码、原值。
5. **运行历史与下载**：每次运行固定引用当时的 `mapping_revision`，可下载目标 CSV、错误行 CSV、配方 JSON。改映射不会回写旧运行。

页面路径：

| 页面 | 路径 |
| --- | --- |
| 落地页 | `/` |
| 当前映射 | `/app` |
| 我的映射 / 映射详情 / 编辑 | `/app/mappings`、`/app/mappings/{id}`、`/app/mappings/{id}/edit` |
| 试跑 / 运行 | `/app/mappings/{id}/run`、`POST .../preview`、`POST .../run` |
| 运行历史 / 结果 | `/app/runs`、`/app/runs/{id}` |
| AI 复核台 | `/app/runs/{id}/review`、`/app/reviews/{id}`、`/app/reviews/{id}.md` |
| 导入源表 | `/app/imports/new`、`POST /app/imports/preview` |
| 目标表定义 | `/app/schemas` |
| AI 助手 / 设置 | `/app/assistant`、`/app/settings`、`/app/settings/ai` |
| 健康检查 | `/health` |

## 固定转换（白名单，不执行用户代码）

参数写法 `key=value; key=value`，保存时逐项校验。

| 转换 | 参数 | 行为 |
| --- | --- | --- |
| `trim` / `upper` / `lower` | — | 去首尾空格、大小写 |
| `date` | `format=auto\|ymd\|mdy\|dmy` | 支持 `2026-01-02`、`2026/01/02`、`2026.01.02`、`20260102`；`05/06/2026` 双向合法时报 `date_ambiguous`，必须显式指定 |
| `datetime` | `format=auto` | `YYYY-MM-DD HH:MM[:SS]` → `YYYY-MM-DD HH:MM` |
| `int` | — | 去千分位取整 |
| `decimal` | `decimals=0–6` | Decimal 四舍五入，默认 2 位 |
| `unit` | `factor`、`decimals` | 例：分 → 元 `factor=0.01; decimals=2`，去 `¥/￥` |
| `enum` | `map=原值:目标值\|…` | 未命中报 `enum_unknown`，不原样放过 |
| `split` | `sep`、`index`、`strip` | 按分隔符取第 N 段（从 0 计），越界报 `split_range` |

## 数据模型

`schemas` / `mappings` / `mapping_revisions` / `runs` / `run_rows` / `row_issues` / `assistant_drafts` 七张表；Alembic 迁移 `0001`（旧 records）→ `0002`（工作台）。旧 v0.1.1 数据库即使没有 `alembic_version`，也会先 stamp 到 `0001` 再升级，`records` 数据保留。

## 验证

```powershell
uv run ruff check .
uv run mypy column_map
uv run pytest -q --cov=column_map --cov-report=term --cov-fail-under=75
uv run python scripts/check_migrations.py
uv run python scripts/export_examples.py
uv run python scripts/capture_ui.py
```

当前本地结果：ruff 通过、mypy 23 个文件通过、38 个测试通过、覆盖率 78.39%；迁移脚本覆盖空库、带版本旧库、不带版本旧库；截图 28 张（1280 / 768 / 390 / 360）与一段真实操作 GIF。

### v0.1.6 AI 复核台

在每次运行结果上发起 AI 复核：模型先读运行摘要，再按真实工具返回选择问题清单、单条阻断问题或映射依据；给出风险判断、业务解释和可编辑的处置说明，轨迹可追溯，说明可保存、可导出 Markdown。行数、必填判定、转换和错误码仍由领域层计算；模型不接触源表全文和目标 CSV 全文。

### v0.1.5 设置保存

![设置保存 1280](assets/shots/column-map-v0.1.5-settings-1280-saved.png)

![设置保存 390](assets/shots/column-map-v0.1.5-settings-390-saved.png)

设置页真实表单 POST 303 到 `?saved=1`；保存提示出现，去查询串刷新后提示消失、称呼/单位保留。4 张截图与逐项检查见 `assets/evidence/column-map-v0.1.5-settings-ui.json`；手机为 390×844/DPR 2 模拟。

## 产物

- `examples/contacts-target.csv`、`orders-target.csv`：目标表真实输出（UTF-8 BOM）
- `examples/contacts-errors.csv`、`orders-errors.csv`：错误行，列为行号/目标字段/错误码/原始值/说明
- `examples/contacts-recipe.json`、`orders-recipe.json`：映射、revision、源表 SHA、输出 SHA
- `examples/determinism.json`：两次重跑的 SHA 对照
- `assets/shots/column-map-*.png`、`assets/demo.gif`：Playwright 真实页面证据

## 边界

- 单机工具，无账号体系；源表、映射、运行和输出保存在本地 SQLite。
- AI 助手只给候选，不保存、不运行；AI 复核台的判断、解释和处置说明都要人工核对，不改变原运行记录；真实模型连接需要你自己的 Key，仓库不代验。
- 目标表字段是代码里的固定契约；加字段需要改代码和迁移，不在页面上随手改。
- 未做多表 join、公式计算、任意脚本执行；这些不在本产品范围内。

## 作者与许可

大钊 · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 17382987315

MIT License，见 [LICENSE](LICENSE)。


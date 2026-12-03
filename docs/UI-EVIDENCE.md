# UI 证据

## v0.1.5 设置页（同提交）

本机真实服务 + Playwright + Edge 158 headless。4 张截图：

| 文件 | 视口 | 页面 |
| --- | --- | --- |
| `assets/shots/column-map-v0.1.5-settings-1280-initial.png` | 1280×900 | 设置初始态，页脚 v0.1.5 |
| `assets/shots/column-map-v0.1.5-settings-1280-saved.png` | 1280×900 | 保存后，显示“设置已保存” |
| `assets/shots/column-map-v0.1.5-settings-1280-refreshed.png` | 1280×900 | 去查询串刷新，提示消失、值保留 |
| `assets/shots/column-map-v0.1.5-settings-390-saved.png` | 390×844 / DPR 2 | 手机保存后，无横向溢出 |

真实表单 POST 303 到 `/app/settings?saved=1`；桌面保存“大钊/列”，手机保存“大钊手机/行”，设置文件与页面一致。逐项检查和哈希见 `assets/evidence/column-map-v0.1.5-settings-ui.json`，4 组全 true。

## v0.1.4（历史）

v0.1.4 的 24 张截图由 `scripts/capture_ui.py` 生成：临时 SQLite、真实 Uvicorn、Playwright Chromium，按 CSS 视口尺寸截取；不是拼接静态稿。页面数据来自种子运行与真实表单提交。

## 截图清单

| 文件 | 视口 | 页面 / 状态 | 断言 |
| --- | --- | --- | --- |
| `column-map-landing-1280.png` | 1280×900 | 落地页，三行 headline、四步、最近运行、目标表前 5 行 | 12 行 / 7 通过 / 6 问题可读出 |
| `column-map-workbench-1280.png` | 1280×900 | 当前映射，7 条接线、5 个问题行、目标表预览 | 接线图与导出 CSV 同源 |
| `column-map-mappings-1280.png` | 1280×900 | 我的映射，两张目标表、revision、最近运行 | 卡片数字与运行表一致 |
| `column-map-mapping-1280.png` | 1280×900 | 映射详情，接线、版本记录、运行历史、源表样本 | 历史运行固定 revision 1 |
| `column-map-edit-1280.png` | 1280×900 | 编辑映射，7 个目标字段的源列/转换/参数 | 生日显示 format=auto，金额显示 factor |
| `column-map-run-1280.png` | 1280×900 | 运行结果，问题按第 4/5/7/10/13 行分组 | 每条带错误码与原值 |
| `column-map-runs-1280.png` | 1280×900 | 运行历史，种子两次运行 | 版本、行数、问题数可见 |
| `column-map-import-1280.png` | 1280×900 | 导入表单，样例文本已填 | 文件/粘贴二选一 |
| `column-map-import-preview-1280.png` | 1280×900 | 解析 12 行，重复表头「电话#2」 | 重复表头提示与改名可见 |
| `column-map-preview-1280.png` | 1280×900 | 试跑前 5 行，逐单元格通过/错误 | 第 4 行生日显示“日期有歧义” |
| `column-map-conflict-1280.png` | 1280×900 | base_revision=0 提交 | 409 页面出现，不覆盖 |
| `column-map-error-1280.png` | 1280×900 | 缺列源表试跑（只有姓名/电话） | “源列不存在”回到运行表单 |
| `column-map-schemas-1280.png` | 1280×900 | 两张目标表的字段、类型、必填 | 必填字段可见 |
| `column-map-assistant-1280.png` | 1280×900 | AI 助手未配置态 | 不伪装模型，手填退路可见 |
| `column-map-settings-1280.png` | 1280×900 | 设置页，身份与模型状态 | Key 掩码显示 |
| `column-map-404-1280.png` | 1280×900 | 不存在的路径 | 404 有回退入口 |
| `column-map-landing-390.png` | 390×844 | 落地页单列 | 无整页横向溢出 |
| `column-map-workbench-390.png` | 390×844 | 工作台单列、接线纵向三段 | 无横移；表格面板内横滑 |
| `column-map-mapping-390.png` | 390×844 | 映射详情单列 | 版本与运行历史可读 |
| `column-map-run-390.png` | 390×844 | 运行结果单列、问题分组 | 错误码不挤成单字 |
| `column-map-workbench-768.png` | 768×900 | 平板工作台 | 无横移 |
| `column-map-run-768.png` | 768×900 | 平板运行结果 | 无横移 |
| `column-map-workbench-360.png` | 360×780 | 最窄工作台 | 无横移 |
| `column-map-run-360.png` | 360×780 | 最窄运行结果 | 无横移 |

`_assert_no_overflow()` 在每个 390/768/360 页面检查 `document.body.scrollWidth <= innerWidth + 1`，并实际把窗口滚到最右，确认 `scrollX == 0`；面板内部表格保留局部横滑（移动端表格最小 620px）。

## 真实操作 GIF

`assets/demo.gif` 是 Playwright 录屏后由 ffmpeg 转码，流程：当前映射 → 编辑映射（备注“把生日固定为 mdy”）→ 试跑前 5 行 → 滚到第 4 行歧义单元格 → 运行结果第 4 行问题。不是合成动画。

## 已核对的交互

- 导入：粘贴 12 行联系人表 → 预览显示重复表头「电话#2」与行数 → 创建映射进入编辑页。
- 试跑：前 5 行中张三/李四通过，王五因手机号空 + 生日歧义被挡住；每个单元格单独标红。
- 全量：12 行 → 7 行进入目标表，5 行 6 条问题；目标 CSV 只含通过行。
- 错误行：运行结果按原表行号分组，第 4 行两条（手机号/生日），链接锚点唯一。
- 版本：保存生成 revision 2；种子运行仍显示 revision 1；旧 revision 提交返回 409。
- 缺列：只给姓名/电话时，试跑在读取行之前就报“源列不存在”，不产生半张表。
- 下载：目标 CSV、错误 CSV 带 UTF-8 BOM；配方 JSON 记录 mapping/source/output SHA。
- 手机：接线图纵向堆叠，指标卡单列，表格面板内横滑，按钮全宽。

## 未覆盖 / 边界

- 真实用户试用、真实弱网、手机软键盘展开未实测。
- 真实模型连接未用开发者 Key 代验；AI 页只验证未配置态与草稿回填，模型候选需要用户自己的 Key 触发。
- 未做 Excel `.xlsx`、多表 join、公式或任意脚本；输入限定 CSV。
- 截图在 Windows 本机 Chromium 生成；CI 的 `ui-evidence` job 在 Ubuntu 重跑同一脚本并上传 artifact。

## 真实路由截图（D5）

- 截图不是离线模板渲染：同提交启动 uvicorn，SQLite 中创建真实暂停任务，Playwright 访问 `/app/review-tasks/{task_id}`。
- 宽度：1280 / 768 / 390 / 360；证据 JSON 同时记录取消 POST、恢复 POST 与完成态页面检查。

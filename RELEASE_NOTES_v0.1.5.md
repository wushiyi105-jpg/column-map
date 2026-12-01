# Column Map v0.1.5

补件版本：设置页桌面/手机保存与刷新证据。

## 变更

- 设置页 `POST /app/settings` 返回 `303 /app/settings?saved=1`，页面显示“设置已保存”；去掉查询串刷新后提示消失、称呼/单位保留。
- 新增 4 张同提交 Edge 截图：桌面 1280 初始/保存/刷新、手机 390/DPR 2 保存后。
- 新增设置保存/刷新测试；Docker/GHCR 标签同步到 0.1.5。

## 验证

- 代码提交 `1b733a9ae4a87eccfffad17abc3566ecd167dac0`；master CI `46685265101` 四 job 全 success。
- CI 34/34、coverage 78.15%（本地 80.10%）、ruff、mypy 22 源文件 0 问题；迁移三种库、真实样例导出、CLI smoke 通过。
- GHCR `column-map:0.1.5` digest `sha256:95a3625f8025984bc82680f71da632935b251d7b4102a5b26fa2b99999ee3f73`；容器 `/health` 返回 version 0.1.5。
- 设置文件与页面值一致；桌面与手机无横向溢出。

## 边界

手机为 Playwright 390×844/DPR 2 模拟，不是真机；真实用户、真实模型连接、弱网/旧安卓未验证。本机无 Docker，容器健康检查只在 CI。

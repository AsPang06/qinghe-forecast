# 业务闭环与四角色权限验证

本目录记录业务闭环、角色权限、浏览器工作台与冻结回归的验证结果。

## 关键结果

- HTTP 全链路端到端通过：`http-e2e.json` 中 `pass=true`，覆盖登录、四角色权限、方案、起报、复核、签发、回放、产品更正、质控、监控、审计与通知。
- 基础工作台无头 Edge 验收：`ui-e2e.json` 对应 `checks=42 screenshots=9`，覆盖四角色登录、方案、起报/详情、告警确认、监控、审计、签发与更正、回放与导出入口。
- 四场冻结回归：`regression.json` 记录四场指标，DC 不低于冻结基线。
- 轻量契约检查：`contract-validation.log` 记录 OpenAPI 结构、RBAC 与信任边界检查通过。

## 附件

- `http-e2e.json`、`http-e2e.log`：HTTP 端到端原始结果。
- `ui-e2e.json`、`ui-*.png`：浏览器端到端结果与 9 张截图。
- `regression.json`、`regression.log`：冻结回归结果。
- `contract-validation.log`、`unittest-full.log`、`environment.txt`：门禁日志与环境记录。

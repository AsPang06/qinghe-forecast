# ADR-0003：OpenAPI 3.1 契约先行与服务间零信任边界

- 状态：建议采纳；本日已写契约并验证，HTTP 实现未开始
- 日期：2026-12-25
- 关联：`openapi.yaml`（QH-API-001 v0.1.0）、QH-SRS-001、`tools/validate_contract.py`

## 背景

前端、应用和模型三方最容易在字段、角色、错误码和异步状态上各自解释；若模型接口接受原始参数或直写业务库，数值实验会绕过冻结、权限与审计。

## 决策

- `openapi.yaml` 是唯一 HTTP/JSON 契约；前后端不各自维护字段清单。应用资源挂 `http://app:8000`，模型资源在 operation 级覆盖 servers 到 `http://model:8001`。
- 用户侧用 bearer 短期会话和 RBAC；每个应用 operation 用 `x-required-roles` 声明角色，服务端仍需强制校验。forecaster 发起/回放，chief 复核/签发，admin 管理参数与方案、看审计但不签发，inspector 确认告警但不签发。
- 写业务统一 `Idempotency-Key`（模型侧用 body `request_id`）；错误统一 `ErrorEnvelope{error:{code,message,request_id,details?}}`，以稳定 code 而不是文案作客户端分支。
- 模型请求只含 `request_id, basin, params{模型/参数集版本引用}, input{rain_mm,evap_mm,state0}`，`additionalProperties:false`；无原始参数、无用户身份。参数真值只由应用管理员在只读参数集接口查看，展示层不直连数据库/模型。
- 异步任务状态 `queued→running→succeeded|failed`；发布状态 `draft→issued` 或 `draft→returned`（终态）；未成功不得签发，未签发产品查询必须 409 `PRODUCT_NOT_ISSUED`，重复签发 409 `PRODUCT_ALREADY_EXISTS`，越权 403 `ROLE_NOT_ALLOWED`。

## 验证

- 轻量检查：`tools/validate_contract.py` 检查 28 个 operation、10 个应用业务写入、60 个 schema、220 处引用、operationId 唯一、路径参数、Idempotency-Key、角色矩阵及模型请求防参数透传。
- 外部检查：Redocly CLI 2.99.0 `lint openapi.yaml --extends=minimal` 验证通过，包含示例 schema 一致性；这不是业务实现测试，也不能替代后续端到端测试。
- CI 与 PR 模板要求契约变更时重跑，未跑不等于通过。

## 后果

- 正面：接口讨论有可执行文件；测试可从契约生成/对照；安全边界明文化。
- 代价：OpenAPI 手工维护需防漂移；实现期要增加路由/schema/权限/示例一致性测试，不能只依赖文档校验。


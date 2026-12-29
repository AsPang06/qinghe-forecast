# ADR-0003：以 OpenAPI 3.1 为 HTTP 契约并隔离服务信任边界

- 状态：**已采纳（已实施）**
- 关联：[`openapi.yaml`](../../openapi.yaml)（QH-API-001 v0.2.0）、[QH-ARC-001](../architecture.md)、[QH-SRS-001](../SRS.md)、[ADR-0001](0001-modular-monolith-and-model-service.md)

## 背景

前端、应用与模型服务若各自维护字段和状态解释，会产生错误类型、错误角色和错误异步语义。模型接口若接受任意可调参数或业务身份，就绕过了参数冻结、RBAC 与审计；前端若直接讲模型端口，则绕过业务校验。课程交付需要一份可检查的 HTTP 契约，但静态检查不能冒充形式化证明或渗透测试。

## 决策

1. **单一契约源**：`openapi.yaml`（OpenAPI 3.1、`info.version: 0.2.0`）描述应用资源和独立模型服务的 HTTP/JSON。当前接口覆盖认证、事件/序列、参数集运行期登记、方案及生命周期/调度、参数集灰度/晋升/回滚、预报/回放/初态/导出、只读对比与误差分析导出、产品、质控告警、审计、日监控及模型运行/作业查询，共 42 个 operations。实际响应由 FastAPI/Pydantic 处理；契约中的角色矩阵与代码校验共同维护，`tools/validate_contract.py` 做轻量静态一致性核验（当前 42 operations、17 app_writes、84 schemas、348 refs；包含课程 UC3 对比/误差分析 `compareForecasts`、`getForecastErrorAnalysis` 与 `ForecastComparison` 等模型，以及 R4 参数集登记、灰度启动/查询/调整/晋升/回滚操作和 `ParamSet*`、`Rollout*` 模型）。
2. **用户侧认证与 RBAC**：应用仅接受 `Authorization: Bearer` 会话；登录会话令牌随机生成，库内只存摘要，可过期/撤销。口令为 PBKDF2-HMAC-SHA256 派生值。每个业务 operation 由服务端按角色强制授权并在契约 `x-required-roles` 标注；前端不显示原始参数真值，也不以隐藏按钮代替权限。
3. **角色最小权限**：`forecaster` 起报/回放；`chief` 复核退回/签发/更正与排队初态校正；`admin` 管理方案配置/生命周期/受控删除、运行期登记只读参数集新版本、对活动方案发起/调整/晋升/回滚参数集灰度，查看已登记参数集与审计/监控；`inspector` 查询并确认质控告警、查看监控。`compareForecasts`、`getForecastExport`、`getForecastErrorAnalysis` 对四个已登录角色只读开放，不写库、不产生产品；灰度查询对四个已登录角色只读开放，参数集登记与灰度写操作仅 `admin`。任何角色都不能以请求字段自选更高权限，模型服务也不替业务服务决定签发权。
4. **模型服务独立信任域**：模型 operation 覆盖 servers 到模型进程地址，仅接受 `X-Internal-Token`（常量时间比较）保护的冻结版本引用、轨迹数组、初态与幂等键；严格拒绝额外/未知字段。应用不向模型传原始可调参数、用户令牌、Token 或个人身份。运行期登记的只读参数集版本在提交预报时由应用冻结 YAML 原文与 SHA-256 到受保护任务载荷，模型服务再次校验名称、版本、哈希并解析 16 参数后才计算；内置磁盘参数集仍按只读文件校验。模型作业落在自己的 SQLite，不与业务库共享连接。
5. **统一异步与错误语义**：所有业务写接口要求 `Idempotency-Key`，同键同载荷返回首次结果、异载荷冲突；统一 `ErrorEnvelope` 不泄露堆栈。预报提交先入 `queued` 后由 worker 执行，产品签发/更正只接受已成功草稿并保留冻结内容与摘要；契约版本与各层验证结果以 `openapi.yaml` 和[测试报告](../测试报告.md)为准。

## 后果与验证

- 正面：前端与测试可按契约定位端点、字段与角色；服务间边界可用静态角色矩阵、后端越权测试和模型鉴权单测验证，减少隐式耦合。
- 代价与边界：契约是手写 YAML 与实现的约定，轻量校验不验证所有运行时响应、所有 OpenAPI 工具兼容性或安全漏洞；需要测试和评审持续约束。共享内部令牌是单机部署的简化秘密模型，不等同于生产身份联邦、mTLS 或密钥轮换系统。前端/模型端口仍需网络与部署边界配合。
- 实施位置：`openapi.yaml`、`tools/validate_contract.py`、`src/qinghe/api.py`、`security.py`、`model_service.py`、`errors.py`；RBAC、模型令牌/字段拒绝与错误信封由 `tests/test_backend.py` 等覆盖。测试与契约结果及未验收边界见[测试报告](../测试报告.md)。
- 未选方案：只有代码无契约（跨端字段漂移）；GraphQL/gRPC 重改造（课程前端与调试工具收益有限）；应用直接调用数值函数或模型接受任意参数（破坏版本冻结与审计边界）。

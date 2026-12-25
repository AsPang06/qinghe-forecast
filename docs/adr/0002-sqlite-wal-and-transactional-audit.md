# ADR-0002：SQLite WAL、显式事务边界与同事务审计

- 状态：建议采纳（二期目标设计；尚未落地）
- 日期：2026-12-25
- 关联：QH-DM-001、QH-ARC-001、`openapi.yaml`

## 背景

方案激活/回滚、预报状态迁移、复核退回、签发都必须可追溯；签发产品的不可变性和“不产生第二份产品”不能靠前端约定。单流域系统的并发写者主要是少量值班人员、一个任务执行器和监控聚合。

## 决策

1. 使用 SQLite（WAL、`foreign_keys=ON`、`busy_timeout`），数据库文件单独目录且不进 Git；每个用例在短事务内完成，事务不跨外部 HTTP 模型调用。
2. Repository + Unit of Work 管理事务；业务规则在 L3 服务中，不在路由和数据库触发器中复制。
3. 状态迁移与审计**同一事务**：`revision` 原子递增、状态更新、审计追加、幂等记录必须一起提交或一起回滚。`UNIQUE(basin_id) WHERE status='active'` 保证至多一个生效方案；`UNIQUE(requested_by,idempotency_key)` 与 `UNIQUE(forecast_id)`（产品）防重复。
4. 审计只追加；按领域模型记录 actor、action、entity、from/to、reason、request_id；完整请求中的职责划分和 DTO 以 OpenAPI 为准。
5. 产品签发事务内：校验预报 succeeded/draft → 计算冻结内容与 SHA-256 → 插入只读产品 → 预报置 issued → `PRODUCT_ISSUED` 审计 → 幂等结果。任何一步失败全回滚；更正另建产品并填 `supersedes_product_id`。数据库层用禁止 UPDATE/DELETE 产品与审计的触发器或等价约束兜底（实现期验收项）。

## 备选与否决理由

- PostgreSQL：并发和运维能力更强，但单流域小团队的首版不必要；若未来多流域/高并发再迁移，领域与 Repository 边界使迁移可控。
- ORM 自动提交/每查询一事务：容易产生“状态改了但审计没写”“产品插了但任务仍 draft”的缺口，否决。
- 事件总线最终一致审计：增加延迟和丢失面，不能接受签发出现无审计窗口。

## 后果

- 正面：部署简单，审计与业务状态强一致；备份为单文件族，需 WAL-aware 备份并演练恢复。
- 代价与风险：SQLite 单写者，长写事务会阻塞其他写者，必须保持事务短；WAL 文件、备份、迁移和并发写测试是实现期验收内容。


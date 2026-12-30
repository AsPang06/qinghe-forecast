# 青河流域洪水预报系统（二期）领域模型

> 文档编号 QH-DM-001　|　版本 **v1.1**　|　状态：已实施；以当前应用库模式与服务规则为准，验证结果见[测试报告](测试报告.md)。
> 相关文档：[SRS](SRS.md)、[总体架构](architecture.md)、[业务流程](diagrams/business-flow.png)、[实体关系图](diagrams/er.png)、[测试报告](测试报告.md)。持久化事实来源为 [`src/qinghe/storage.py`](../src/qinghe/storage.py)；图由 `tools/generate_diagrams.py` 生成。

## 1. 统一语言、标识与时间

- **事件/场次（event）**：有起止时间、时段数、是否留出检验及用途的一组历史资料。当前模式没有独立的 `basins` 表或流域实体；`schemes.basin_id` 是方案归属的流域标识文本，演示数据只有一个流域编码。
- **站点（station）** 与 **观测（observation）**：站点有雨量/面雨量/蒸发/出口断面类型；观测按批次行号与站点保存原值、观测值状态及质控状态，原始令牌 `raw_token` 保留用于追溯。批次（data_batch）是一次导入的不可变结果，同来源同摘要幂等。
- **告警（qc_alert）**：一次质控规则命中，P1 为阻断级、P2 为提示级；状态与处置人、时间、备注和通知渠道独立于原始观测保存。
- **参数集/模型版本**：`param_sets(name, version)` 与 `model_versions(name, version)` 是复合主键的命名版本。模型版本仍只在应用启动时由参数注册表只读登记（登记代码摘要与基线路径），运行期没有注册模型代码/结构的接口。参数集可由启动引导登记，也可由 `admin` 在运行期提交完整只读 YAML 追加登记为不可变新版本：`param_set_artifacts` 保存 YAML 原文、SHA-256、来源（`bootstrap`/`runtime`）、登记人与请求编号，`param_sets` 保存指纹与参数 JSON；同键同载荷幂等返回首次结果，同键异载荷返回冲突，任何新建写请求只要 `(name, version)` 已存在即返回 `409 VERSION_CONFLICT`（同名新版本可追加），已登记版本不可更新/删除。**`param_sets` 没有状态字段，不存在版本生命周期状态机**；`parameters_json` 必须恰好包含 16 个模型参数 `K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X`。
- **参数集灰度（version rollout）**：`version_rollouts` 记录按活动方案对某个已登记参数集目标版本发起的分阶段灰度/晋升/回滚；状态只有 `canary/promoted/rolled_back`，`canary_percent` 为 1–99 的整数并在数据库 CHECK 中约束。`forecast_rollout_assignments` 记录灰度期间新建预报的分配：按 `SHA-256(rollout_id + ":" + forecast_id)` 前 4 字节大端模 100 得 `bucket`，`bucket < canary_percent` 进入 `canary` 组并冻结目标版本，否则进入 `control` 组并沿用方案当前绑定版本；两组的分配都会写入不可改删的分配行（`forecast_id` 主键、`cohort`、`bucket`、`assigned_at`）。历史预报与其产品不变。灰度只针对参数集版本，不切换模型代码/结构，也不做实例级流量路由。
- **方案（scheme）**：选定模型版本、参数集版本、输入场景与调度方式的可治理配置；`scheme_id` 为代理键，`revision` 表示配置修订，`basin_id` 用于“一流域至多一个活动方案”的唯一性范围。
- **输入快照（input_snapshot）**：规范化后不可变的输入载荷及其 SHA-256，可为单场 `event` 或滚动窗口 `window`；预报只引用快照，不随当前方案变化重算。
- **预报（forecast）**：一次异步计算任务及其治理属性。`forecast_kind` 为历史回放或业务运行，`replay_of_forecast_id` 表示人工回放来源。任务执行状态 `task_status` 与产品发布状态 `publish_status` 正交。
- **预报对比与误差分析（只读派生视图）**：两条成功预报（`base` / `other`）的逐时段模拟差与指标差（`other − base`，保留 6 位小数）是查询时计算的结果，**不落表、不产生新实体**；误差分析 CSV 由 `forecast_points` 与 `forecast_metrics` 读取生成。二者与逐时段 CSV 导出对四个已登录角色只读开放，不写业务表、不改任务或产品状态。
- **产品（product）**：由草稿预报签发形成的不可变正式结果；更正是新产品通过 `supersedes_product_id` 指向旧产品，旧行从不改写。
- **时间与标识**：代理标识为带前缀的随机文本（如 `fc_`、`pr_`）；业务时间以 UTC ISO-8601 持久化，展示和调度按 `Asia/Shanghai`。金额不适用；流量为 `m³/s`，雨量、蒸发与水深为 mm。

## 2. 实体与关键约束（27 张应用库表）

### 2.1 身份、资料与质控

| 表 | 关键字段 | 关键约束 |
|---|---|---|
| `users` | `user_id` PK、`username` UNIQUE、`password_hash`、`role`、`is_active`、`created_at`、`last_login_at` | 角色仅 `forecaster` / `chief` / `admin` / `inspector`；口令存 PBKDF2-HMAC-SHA256 派生值而非明文。 |
| `sessions` | `token_hash` PK、`user_id` FK、`expires_at`、`revoked_at` | 会话令牌仅存摘要；可过期、撤销，登出写撤销时间。 |
| `events` | `event_id` PK、`name`、`role`、`start_time`、`end_time`、`n_periods`、`is_holdout`、`description` | 事件为冻结资料批次的时间范围；没有 `basin_id` 外键。 |
| `stations` | `station_code` PK、`station_name`、`station_type`、`unit`、`display_order` | 类型仅 `rainfall` / `areal_rain` / `evap` / `outlet`。 |
| `data_batches` | `batch_id` PK、`event_id` FK、`source_name`、`raw_sha256`、`status`、`imported_at/by`、`observation_count`、`alert_count` | `UNIQUE(source_name, raw_sha256)`；状态 `passed` / `warning` / `quarantined`；批次不可更新或删除。 |
| `observations` | `batch_id` FK、`event_id` FK、`row_no`、`obs_time`、`station_code` FK、`value`、`value_status`、`qc_status`、`raw_token` | 主键 `(batch_id, row_no, station_code)`；`value_status` 为 `observed/missing/suspect`，`qc_status` 为 `pending/passed/warning/rejected`；不可更新或删除。 |
| `qc_alerts` | `alert_id` PK、`batch_id` FK、`event_id`、`obs_time`、`station_code`、`column_name`、`rule_code`、`severity`、`message`、`status`、`detected_at`、`notified_at`、`acknowledged_by/at`、`note`、`notification_channels` | 规则枚举 `missing_value/negative_value/time_regression/interval_violation/schema_violation/range_violation`；严重度 `P1/P2`；状态 `open/acknowledged/closed`；禁止删除，确认只更新处置字段。 |

### 2.2 版本、方案与调度

| 表 | 关键字段 | 关键约束 |
|---|---|---|
| `param_sets` | 复合 PK `(name, version)`、`file_name`、`yaml_sha256`、`parameters_json`、`provenance_json`、`registered_at` | **无状态字段**；启动时由参数注册表加载校验后只读登记，运行期可由 `admin` 追加登记完整 YAML 新版本（不可改既有行）；禁止更新或删除；方案的参数集外键指向该复合键。 |
| `model_versions` | 复合 PK `(name, version)`、`code_sha256`、`baseline_path`、`registered_at` | 冻结模型代码摘要和黄金基线入口；方案外键指向该复合键。 |
| `param_set_artifacts` | 复合 PK `(name, version)` 与 FK→`param_sets`、`yaml_text`、`yaml_sha256`、`source`（`bootstrap`/`runtime`）、`registered_by`、`request_id` | 保存启动引导或运行期登记的参数集 YAML 原文与 SHA-256；通过参数集校验读取；禁止更新或删除。 |
| `version_rollouts` | `rollout_id` PK、`scheme_id` FK、`status`、`canary_percent`、基线/目标的模型与参数集名称/版本及 YAML 指纹、`started_by`、`started_at`、`reason`、`request_id`、`ended_at`、`ended_by`、`end_reason` | 状态 CHECK 仅 `canary/promoted/rolled_back`；`canary_percent` CHECK 1–99；部分唯一索引 `ux_version_rollouts_one_canary` 保证同一方案同一时刻至多一个 `canary` 灰度；该表本身无不可变触发器，状态与结束字段由服务事务更新，不可删除由应用层与审计约束。 |
| `forecast_rollout_assignments` | `forecast_id` PK、`rollout_id` FK、`cohort`（`canary`/`control`）、`bucket`（0–99）、`assigned_at` | 灰度期间每个新建预报写一条分配记录（两组都写），`bucket` 由 `SHA-256(rollout_id + ":" + forecast_id)` 前 4 字节大端模 100 计算，`cohort` 由 `bucket < canary_percent` 决定；禁止更新或删除。 |
| `schemes` | `scheme_id` PK、`basin_id`、`name`、模型/参数集名称与版本、`schedule_mode`、`status`、`revision`、`created_by` FK、`first_activated_at`、`deactivated_at` | 状态 `draft/active/inactive`，版本 ≥1；同流域活动方案由部分唯一索引 `ux_schemes_one_active` 强制；模式列兼容检查包含 `custom`，公开校验仅允许 `manual/daily/flood_season`。 |
| `scheme_revisions` | 复合 PK `(scheme_id, revision)`、`status`、`snapshot_json`、`recorded_at`、`source_action` | 每次登记/变更的不可变快照；方案当前行与修订记录分开保存，禁止更新或删除。 |
| `scheme_deletions` | `scheme_id` PK/FK、`deleted_by` FK、`deleted_at`、`reason`、`request_id` | 删除是墓碑：仅隐藏从未产生预报/调度结果的非活动方案；原 `schemes` 行、修订、审计保留；禁止更新或删除。 |
| `scheme_schedules` | `scheme_id` PK/FK、`schedule_mode`、`local_time`、`flood_start`、`flood_end`、`source_event_id` FK、`lead_periods`、`next_offset`、`next_due_at`、`state`、`terminal_reason`、`created_by` FK、`created_at` | 仅 `daily/flood_season`；状态 `waiting/exhausted/blocked`；`local_time` 为 `HH:MM`；滚动时每段以 `lead_periods` 为步长。 |
| `schedule_runs` | `run_id` PK、`scheme_id` FK、`scheduled_for`、`forecast_id` FK/null、`input_offset`、`status`、`reason`、`created_at` | `UNIQUE(scheme_id, scheduled_for)` 保证同槽位只处理一次；状态 `created` 或 `skipped`；跳过不产生预报。 |

### 2.3 预报、快照与初态校正

| 表 | 关键字段 | 关键约束 |
|---|---|---|
| `input_snapshots` | `snapshot_id` PK、`event_id`、`snapshot_kind`、`created_by` FK、`created_at`、`payload_json`、`payload_sha256` UNIQUE | 只读冻结输入，`payload_sha256` 由规范 JSON 计算；校正生成新行或复用同摘要行，旧行保留；禁止更新或删除。 |
| `forecasts` | `forecast_id` PK、`scheme_id` FK、`scheme_revision`、`snapshot_id` FK、`forecast_kind`、`priority`、`task_status`、`publish_status`、`replay_of_forecast_id` 自引用、`requested_by` FK、`attempt_count`、`duration_ms`、`error_code/message/retryable`、`state_end_json`、`audit_id`、`request_id`、`frozen_model_name/version`、`frozen_param_set_name/version`、`frozen_yaml_sha256` | `forecast_kind` 为 `historical_replay/operational`；`task_status` 为 `queued/running/succeeded/failed`；`publish_status` 为 `draft/returned/issued`；`failed` 当且仅当 `error_code` 非空，`succeeded` 当且仅当 `state_end_json` 非空；尝试次数持久递增。 |
| `forecast_points` | 复合 PK `(forecast_id, period_index)`、`timestamp`、`rain_mm`、`evap_mm`、`observed_q_m3s`（可缺）、`sim_q_m3s`、`q_in_m3s`、`qs_m3s`、`qi_m3s`、`qg_m3s`、`r_mm`、`e_mm`、`w_mm`、`s_mm` | 每个成功预报的冻结过程线；`observed_q_m3s` 仅在资料可用时非空；禁止更新或删除。 |
| `forecast_metrics` | `forecast_id` PK/FK、`dc`、`rmse`、`kge`、峰值指标、径流深指标、`na_reason` | 成功预报的派生核对指标；不适用时保留空值与原因，不用 0 代替缺测；禁止更新或删除。 |
| `initial_state_adjustments` | `adjustment_id` PK、`forecast_id` FK、`version`、`previous_snapshot_id`、`new_snapshot_id`（均 FK）、`before_json`、`after_json`、`reason`、`approved_by` FK、`approved_role`、`adjusted_at`、`request_id`、`UNIQUE(forecast_id, version)` | 只追加值班长对 `queued` 任务七状态初态的校正历史；原值、新值、原因、人和新旧快照同事务保存。 |

### 2.4 产品、审计、幂等与通知

| 表 | 关键字段 | 关键约束 |
|---|---|---|
| `products` | `product_id` PK、`forecast_id` UNIQUE/FK、`content_json`、`content_sha256`、`issued_by` FK、`issued_at`、`opinion`、`supersedes_product_id` 自引用、`audit_id` UNIQUE | 仅由已成功草稿签发；内容为冻结 JSON 与 SHA-256；部分唯一索引 `ux_products_one_successor` 保证每个产品至多被更正一次；不可变。 |
| `audit_logs` | `seq` 自增 PK、`audit_id` UNIQUE、`occurred_at`、`actor_user_id` FK（可空）、`actor_label`、`actor_role`、`action`、`entity_type/entity_id`、`from_state/to_state`、`reason`、`details_json`、`request_id`、`prev_hash`、`entry_hash` | 只追加；`action` 检查允许 19 类业务动作（含 `PARAM_SET_REGISTERED`、`ROLLOUT_STARTED`、`ROLLOUT_PERCENT_CHANGED`、`ROLLOUT_PROMOTED`、`ROLLOUT_ROLLED_BACK`）；`prev_hash/entry_hash` 形成应用层审计链；禁止更新或删除。 |
| `idempotency_keys` | 复合 PK `(actor_user_id, scope, idem_key)`、`request_sha256`、`status_code`、`response_json`、`headers_json`、`created_at` | 记录首次成功响应；同调用者/作用域/键同摘要重放首次响应，异摘要冲突；不可变。 |
| `notifications` | `notification_id` PK、`event_type`、`entity_type/entity_id`、`payload_json`、`created_at`、`status`、`attempts`、`last_attempt_at`、`delivered_at`、`next_attempt_at`、`last_error`、`delivered_channels_json`、`UNIQUE(event_type, entity_id)` | outbox 式事件通知，事件 `product_issued/qc_alert/forecast_failed/flood_warning`；状态 `pending/delivered/failed`；与业务事务同库写入，投递失败不伪造成送达。 |
| `flood_warnings` | `warning_id` PK、`source_kind/source_id`、`event_id`、`forecast_id` FK、`station_code`、`metric`、`level_code/level_name`、`severity`、`threshold`、`peak_value`、`triggered_at`、`periods_exceeded`、`message`、`status`、`detected_at`、`notified_at`、`acknowledged_by/at`、`note`、`notification_channels` | 超警预警（O2）：`UNIQUE(source_kind, source_id, station_code, metric, level_code)`；禁止 DELETE，确认只更新处置字段；与预报成功结果/通知入箱/审计同事务写入。 |

模型服务另有独立作业库 `model_jobs`，由模型进程独占持有，不属于应用库外键或业务审计；应用只通过受令牌保护的 HTTP 访问。此处不列出辅助索引与迁移细节，完整 DDL 以 `storage.py` 为准。

## 3. 主要关系与基数

- 用户 1—N 会话/预报/方案（按创建、申请或签发角色）；事件 1—N 批次，批次 1—N 观测与告警，观测多—1 站点。
- 模型版本、参数集各自 1—N 方案；方案 1—N 修订、1—0/1 调度定义、1—N 预报；方案 0/1 删除墓碑。预报多—1 一个当前生效方案版本；方案删除不级联删除历史。
- 一个预报引用一个输入快照；同一预报可经多次校正引用多份历史快照，校正表以 `previous→new` 成对记录。一个预报可人工回放为多个新预报（`replay_of_forecast_id`）。
- 预报 1—0/1 过程线集合（`forecast_points` 每时段一行）、0/1 指标行、0/1 产品；回放或更正不覆盖原预报。
- 两条成功预报可随时经只读对比服务派生逐时段差与指标差；对比结果与误差分析 CSV 不落表，不参与上述基数关系。
- 产品 1—0/1 后继（唯一 `supersedes_product_id`），形成不分叉的更正链；原产品一直是链上有效历史事实，不存在删除或状态改写。
- 方案 1—N 调度槽位 `schedule_runs`，一个 `created` 槽位 0/1 预报，`skipped` 槽位无预报；调度定义 1—1 当前游标状态。
- 通知按 `(event_type, entity_id)` 唯一，审计通过 `(entity_type, entity_id)` 多态引用业务对象，不设外键，也不随业务对象删除。

## 4. 状态机

```text
方案 status：      draft ──激活──▶ active ──停用──▶ inactive ──激活──▶ active
                    │                │                 │
                    └──删除*──▶ deleted（墓碑，保留原行）◀──删除*──┘   * 不得有预报/调度引用，活动方案不可删

预报 task_status： queued ──worker 认领──▶ running ──▶ succeeded
                                                        └──▶ failed（重试耗尽/不可重试，终态）
预报 publish_status：draft ──chief 退回──▶ returned（终态，不可签发）
                       └──chief 签发（仅 succeeded）──▶ issued（只读；更正是另一个新预报/产品）
参数集灰度 status： canary ──调整比例（1–99）──▶ canary
                      ├──promote──▶ promoted（方案绑定更新为目标版本并生成新修订）
                      ├──rollback（canary 阶段）──▶ rolled_back（仅终止灰度，方案绑定不变）
                      ├──rollback（promoted 阶段）──▶ rolled_back（恢复基线绑定并生成新修订）
                      └──方案停用/被新激活或回滚取代──▶ rolled_back（自动终止，审计 automatic=true；方案不可删除）
调度 state：       waiting ──输入耗尽──▶ exhausted（INPUT_EXHAUSTED）
                       └──前序失败──▶ blocked（PREDECESSOR_FAILED）；前序排队/运行则保持 waiting
质控告警 status：   open ──inspector 确认──▶ acknowledged；closed 为模型保留状态
```

- `param_sets` 无状态字段：参数集版本一经登记即不可变，模型版本只在进程启动时登记；具有状态机的是方案（`draft/active/inactive` + 删除墓碑）、预报（`task_status`/`publish_status`）、参数集灰度（`canary/promoted/rolled_back`）、调度（`waiting/exhausted/blocked`）与告警（`open/acknowledged/closed`）。
- 参数集灰度状态迁移：`canary → promoted` 由管理员晋升触发，把方案当前参数集版本切换为目标版本（产生方案修订/审计）；`canary → rolled_back` 终止灰度、不改方案；`promoted → rolled_back` 恢复灰度启动时的基线绑定并生成方案修订；方案停用或被新激活/新回滚方案取代时，进行中的 `canary` 灰度自动置 `rolled_back`（`end_reason` 记录 `SCHEME_DEACTIVATED` 或取代原因，`details.automatic=true`）；已有灰度历史的方案不可受控删除。不存在 `superseded/cancelled` 状态、100% 晋升门槛或级联回滚下游灰度。
- `queued` 初态校正不改变任务状态，只改当前 `snapshot_id` 并追加校正版本；被认领为 `running` 后不可再校正。
- `publish_status=draft` 包含尚未执行/失败的任务，但只有 `succeeded` 草稿可签发或作为更正源。退回、失败、重试耗尽均不产生正式产品。
- 调度 `next_due_at` 仅在到点且前序条件满足时推进/创建槽位；`exhausted`、`blocked` 为终态，不自动跳过失败段；当前公开 API 不提供修改/重置游标。
- 方案每次有效变更产生新修订快照；删除只隐藏普通查询，不抹除 `scheme_revisions`、审计、预报或产品。

## 5. 核心业务不变式及落点

| 编号 | 不变式 | 数据库/服务落点与自动化证据 |
|---|---|---|
| I1 | 一个流域至多一个 `active` 方案；活动方案须先停用才可回滚/删除 | `ux_schemes_one_active` 部分唯一索引 + `governance.py` 原子事务；`tests/test_day27.py`、`tests/test_scheme_delete.py`。 |
| I2 | 原始资料、快照、修订、过程线、产品、审计等关键事实不被原地改写或物理删除 | SQLite 不可更新/删除触发器；修订/产品/审计服务只插入；`tests/test_backend.py`、`test_day27.py`。 |
| I3 | 预报输入与版本冻结在提交时刻；回放另建任务，不改原预报 | 提交时写 `input_snapshots`、`forecast_kind` 与冻结模型/参数列；worker 只读冻结引用；`tests/test_day27.py`。 |
| I4 | 同调用者同作用域幂等键只产生一个业务结果；异载荷不能复用 | `idempotency_keys` 主键与请求摘要比较，在业务事务内保存/读取；`tests/test_day27.py`、`test_phase2.py`、`test_scheme_delete.py`。 |
| I5 | 有未澄清（`open`）P1 告警的批次不得起报新预报；确认后可继续 | `forecasting.py` 在写任务前检查，409 `STATE_CONFLICT` 携带阻断告警；`tests/test_day28.py`。 |
| I6 | 只有 `chief` 可退回、签发、更正与排队期初校正；其他角色越权 403 | `security.py`/`api.py` 角色依赖 + 服务校验；`tests/test_day27.py`、`test_day28.py`、`test_phase2.py`。 |
| I7 | 正式产品只读，更正必须基于另一份新的成功草稿、同流域且指向链尾；每产品至多一个后继 | `products.py` 校验目标已签发、同流域、不同预报、未替代；`ux_products_one_successor` 兜底；`tests/test_day28.py`。 |
| I8 | 初态校正只允许 `chief` 对 `queued` 且确实改变七状态；旧快照、前后值、版本与原因全部保留，幂等不重复 | `adjustments.py` 事务 + `initial_state_adjustments` 唯一版本；`tests/test_phase2.py`。 |
| I9 | 自动调度只在活动方案到期时创建 `queued`；前序未成功不滚动，失败/耗尽终态不改写 | `scheduler.py` `_tick_one` 原子游标/槽位/检查 + `schedule_runs` 唯一键；`tests/test_phase2.py`。 |
| I10 | 方案删除仅管理员、仅无预报/调度引用的非活动方案，保留墓碑与历史 | `delete_scheme` 权限、活动/引用冲突检查、`scheme_deletions` + `SCHEME_DELETED` 审计同事务；`tests/test_scheme_delete.py`。 |
| I11 | 审计只追加且可校验哈希链；关键动作与业务状态变更同事务 | `audit_logs` 触发器 + 服务追加；`tests/test_day27.py`、`test_day28.py`、备份恢复脚本。 |
| I12 | 通知先入箱，再本地日志/webhook 投递；失败可重试，不反写已提交业务 | `notifications.py`、`operations_worker.py`、`notifications` 状态字段；`tests/test_day28.py`、`test_day29.py`。 |
| I13 | 对比与两类 CSV 导出只针对成功预报；对比要求逐时段 `timestamp` 与观测基线一致，否则 `409` 拒绝；全程只读，不写业务表、审计、任务或产品 | `forecasting.py` `compare_forecasts`/`export_forecast_error_analysis_csv` 写事务前拒绝；`tests/test_uc3_review.py`；`_evidence/forecast-review/`。 |
| I14 | 运行期仅允许 `admin` 追加登记参数集新版本，已登记参数集版本不可变、不可删除；灰度只影响新预报的版本冻结，历史预报、过程线与产品不被重写；灰度按任务稳定分桶且只对活动方案生效 | `registry.py` 校验、`rollout.py` 事务与审计、`param_set_artifacts`/`version_rollouts`/`forecast_rollout_assignments` 约束与触发器、`forecasting.py` 冻结时写入、`model_service.py` 运行时 YAML 校验；`tests/test_r4_rollout.py`。 |

## 6. 约束的权威来源与复核

- DDL、迁移与触发器：`src/qinghe/storage.py`；业务迁移与拒绝路径：`forecasting.py`（含 `compare_forecasts`、`export_forecast_error_analysis_csv`、冻结绑定时传入运行期 YAML）、`registry.py`、`rollout.py`、`account`（认证在 `security.py`/`api.py`）、`governance.py`、`products.py`、`adjustments.py`、`scheduler.py`、`notifications.py`、`operations_worker.py`、`model_service.py`；错误映射见 `errors.py`。
- HTTP 读写面与角色矩阵：`openapi.yaml`（`info.version 0.2.0`）与 `tools/validate_contract.py`；当前轻量静态检查得到 **44 operations、18 app_writes、88 schemas、365 refs**（含参数集登记、灰度与课程 UC3 对比/误差分析操作），不等于运行时全量校验或安全认证。课程 UC3 历史场次复盘与版本治理口径见 [SRS](SRS.md)；报告口径见[测试报告](测试报告.md)。
- 验证结果与边界见 [`docs/测试报告.md`](测试报告.md)，原始证据索引见 [`_evidence/README.md`](../_evidence/README.md)。数据库约束只能保证应用路径内的不变量；SQLite 文件属主仍可绕过，所以文档不将触发器/哈希链描述为外部不可篡改或生产级高可用。

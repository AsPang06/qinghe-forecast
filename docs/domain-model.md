# 青河流域洪水预报系统（二期）领域模型

> QH-DM-001 · v0.1（冻结）· 2026-12-25。与 [SRS](SRS.md) 同一需求基线；实体名、状态名与 OpenAPI 一致。本文描述目标设计，不是“已建表”的声明。

![实体关系总览](diagrams/er.png)

> 图源与可编辑版本见 [Mermaid ER 源码](#7-图源mermaid-er-源码)。PNG 为评审快照，字段以正文为准。

## 1. 统一语言与标识

| 概念 | 业务含义 | 标识/版本策略 |
|---|---|---|
| 流域 Basin | 产汇流计算的空间边界。本期仅 `qinghe`（F=2000 km²，Δt=6 h） | `basin_id`；物理属性是模型假设，不当普通可编辑文本 |
| 事件 Event | 一场具有起止时间、初始状态和观测的洪水，如 `event1` | `event_id` 稳定不变；用途标明率定/检验，`event4` 不参与率定 |
| 数据批 Batch | 一次原始 CSV 导入或接入的字节与解析结果 | `batch_id`；`source_name` + `sha256` 唯一约束；原始值保留 |
| 观测 Observation | 某一事件/时刻/站点/要素的原始数值 | (event, time, station, element) 唯一；不因质控失败被篡改或补造 |
| 质控告警 QcAlert | 对异常事实的带规则、位置、受阻状态的可追踪提示 | `alert_id`；与原始观测分表，确认不删除事实 |
| 参数集 ParamSet | 命名且冻结的 16 个新安江参数；Git YAML 是来源 | 业务键 `(name, version)`；`yaml_sha256` 固定字节；如 `calib-2023A@1.0.0` |
| 模型版本 ModelVersion | 可执行的新安江模型实现版本 | `(name, version)`；登记代码/接口指纹；如 `xaj@1.0.0` |
| 方案 Scheme | 流域 + 模型版本 + 参数集 + 资料使用范围 + 调度策略的可发布配置 | `scheme_id`；创建后定义不可变，状态/修订号可递增；如 `SCH-0001` |
| 输入快照 InputSnapshot | 一次计算所依据的规范化序列、初始状态和来源清单 | `snapshot_id`；`payload_sha256` 唯一且不可变 |
| 预报 Forecast | 一次回放/正式计算的异步任务及其结果（草稿生命周期） | `forecast_id`；幂等键按用户+路由去重；`replay_of_forecast_id` 指向被重放对象 |
| 预报过程点 ForecastPoint | 预报/回放逐时段输入、模拟过程与可空实测 | `(forecast_id, period_index)` 主键；`period_index` 0 起始 |
| 签发产品 Product | 值班长对成功草稿签发的不可变发布快照 | `product_id`；`forecast_id` 唯一；签发后无 UPDATE/DELETE；更正另立产品 |
| 审计事件 AuditLog | “谁在何时对哪个实体做了什么、结果如何”的追加记录 | `audit_id` 单调；只插入；可带前后哈希防篡改证据 |

**时间单位约定。** 业务日期时间以 `Asia/Shanghai` 展示、存储为带偏移 ISO-8601；审计同时可给出 UTC。黄金 `event*.csv` 的 `时间` 为本地无偏移时刻，按流域本地时间解释，不随服务器时区改变。`洪峰时段序号` 为 1 起始，数组索引为 0 起始。模型输入顺序与 `timestamps` 严格一一对应，长度固定于一期黄金数据为 40。

## 2. 实体、关键字段与约束

下列为逻辑模型；物理类型可按 SQLite 映射（布尔→`INTEGER CHECK IN (0,1)`、时间→UTC ISO 文本、数组/详情→JSON 文本）。所有业务时间不可为 `NULL`，除非明确标注可空。

### 2.1 基础资料与质量

| 实体 | 关键字段（除主键外） | 关键约束/说明 |
|---|---|---|
| `users` | `username`, `password_hash`, `role`, `is_active`, `created_at`, `last_login_at?` | `username` 唯一；`role ∈ {forecaster, chief, admin, inspector}`；不存明文口令；停用用户不能认证，但历史审计不删 |
| `basins` | `name`, `area_km2`, `dt_hours`, `outlet_name`, `rain_stations_json` | 本期固定一行 `qinghe`（2000，6）；运行代码与资料元数据不一致应拒绝 |
| `stations` | `code`, `name`, `kind`, `unit`, `is_active` | `kind ∈ {rainfall, evap, outlet}`；包含 `AREAL`（面雨量派生站）、`EVAP`、`OUTLET` 以及 6 个雨量站 |
| `events` | `basin_id`, `purpose`, `start_at`, `end_at`, `n_periods`, `peak_period_index`, `initial_state_json`, `is_holdout` | `purpose` 是人类可读用途；独立检验 `is_holdout=1`；黄金场次初始状态只读入库，不从 UI 随意覆盖 |
| `data_batches` | `event_id`, `source_name`, `sha256`, `imported_by`, `imported_at`, `row_count`, `status`, `error_summary?` | `status ∈ {received, accepted, quarantined, rejected}`；同 hash 重复导入幂等；原始层不改写 |
| `observations` | `batch_id`, `event_id`, `obs_time`, `station_code`, `element`, `value`, `unit`, `qc_status` | 唯一键 `(event_id, obs_time, station_code, element)`；`element ∈ {rainfall, areal_rain, pan_evap, discharge}`；数值 `REAL`；空值/缺测以质控问题表达，不以 0 顶替；`qc_status ∈ {pending, passed, warning, rejected}` |
| `qc_alerts` | `batch_id`, `event_id`, `obs_time?`, `station_code?`, `column_name?`, `rule_code`, `severity`, `message`, `status`, `detected_at`, `notified_at?`, `notification_channels_json?`, `acknowledged_by?`, `acknowledged_at?`, `note?` | `rule_code ∈ {missing_value, negative_value, time_regression, interval_violation, schema_violation, range_violation}`；`severity ∈ {P1, P2}`，其中阻断正式预报的为 P1；`status ∈ {open, acknowledged, closed}`；未恢复/未关闭告警保留 |

一期样本的缺测 `-999`、空值、负值、时间回退/非 6 h 间隔是必须检出的规则；`-999` 只报为缺测，不重复计为负值。质控模块只报告、不修补原始值；是否阻断由批次状态与该场次是否被选为正式计算输入共同约束。

### 2.2 版本、方案与快照

| 实体 | 关键字段 | 关键约束/说明 |
|---|---|---|
| `param_sets` | `name`, `version`, `yaml_sha256`, `yaml_path`, `parameters_json`, `provenance_json`, `registered_by`, `registered_at` | 复合主键 `(name, version)`；`yaml_sha256` 唯一；登记内容不可改，只能登记新版本；当前冻结：`calib-2023A/1.0.0`，来源 `best_params.csv`；`initial-v0/0.1.0` 仅对照 |
| `model_versions` | `name`, `version`, `code_sha256`, `interface_version`, `registered_at`, `notes` | 复合主键 `(name, version)`；冻结后不可改；本期引擎 `xaj/1.0.0`，迁移起点 `afc0351` |
| `schemes` | `basin_id`, `name`, `model_name`, `model_version`, `param_set_name`, `param_set_version`, `schedule_mode`, `schedule_json?`, `status`, `revision`, `created_by`, `created_at`, `first_activated_at?`, `deactivated_at?` | 外键引用两个版本注册表；`status ∈ {draft, active, inactive}`；定义字段创建后不可改，`revision` 每次状态迁移+1；同流域至多一个 `active`（SQLite 部分唯一索引 `WHERE status='active'`）；旧版本只能停用/再激活，不覆盖 |
| `input_snapshots` | `event_id?`, `created_by`, `created_at`, `timestamps_json`, `rain_mm_json`, `evap_mm_json`, `state0_json`, `source_batch_ids_json`, `canonicalization`, `payload_sha256` | `payload_sha256` 对规范序列化（UTF-8、键排序、无多余空白、数值采用短小写往返表示）计算；`source_batch_ids_json` 指向实际使用的接受批次；快照只插入，禁止 UPDATE/DELETE；相同内容可复用既有行，不重写 |

方案是“可发布配置”，不是可变草稿袋。`schedule_mode ∈ {manual, daily, flood_season, custom}`；本期最小交付允许 `manual`，其余模式按后续排期实现，写入时校验。回滚是**激活曾激活过的旧方案**，不是拷贝出新参数或覆盖历史。

### 2.3 计算、签发与审计

| 实体 | 关键字段 | 关键约束/说明 |
|---|---|---|
| `forecasts` | `scheme_id`, `scheme_revision`, `snapshot_id`, `forecast_kind`, `priority`, `task_status`, `publish_status`, `replay_of_forecast_id?`, `idempotency_key?`, `requested_by`, `created_at`, `started_at?`, `finished_at?`, `attempt_count`, `worker_ref?`, `error_code?`, `error_message?`, `state_end_json?`, `duration_ms?` | `forecast_kind ∈ {historical_replay, operational}`；`priority ∈ {normal, urgent}`；`task_status ∈ {queued, running, succeeded, failed}`；`publish_status ∈ {draft, returned, issued}`；`replay_of_forecast_id` 自关联；`(requested_by,idempotency_key)` 唯一（键存在时）；错误文本脱敏且不含栈/令牌；执行器只可条件更新合法迁移的状态 |
| `forecast_points` | `forecast_id`, `period_index`, `timestamp`, `rain_mm`, `evap_mm`, `sim_q_m3s`, `observed_q_m3s?`, `q_in_m3s`, `qs_m3s`, `qi_m3s`, `qg_m3s`, `r_mm`, `e_mm`, `w_mm`, `s_mm` | 主键 `(forecast_id, period_index)`；`period_index` 0 起始且连续；仅成功任务可有完整点集；模拟值有限非负；无实测则 `observed_q_m3s=NULL`，不填 0、不伪造 NA 数 |
| `forecast_metrics` | `forecast_id`, `dc?`, `rmse?`, `kge?`, `peak_obs_m3s?`, `peak_sim_m3s?`, `peak_err_pct?`, `peak_time_err_h?`, `runoff_depth_obs_mm?`, `runoff_depth_sim_mm?`, `runoff_depth_err_pct?`, `na_reason?` | 主键/外键 `forecast_id`；历史回放按一期 `metrics.py` 定义算；未来/缺测不具备误差条件时指标为 `NULL`，API 为 `null` 且 `na_reason` 非空；派生值不改写原始过程 |
| `products` | `forecast_id`, `content_json`, `content_sha256`, `issued_by`, `issued_at`, `opinion`, `supersedes_product_id?` | `forecast_id` 唯一且非空；签发人为 active `chief`；`opinion` 非空（2–2000 字符）；`content_json` 冻结标题、流域、签发信息、`supersedes_product_id`、方案/参数/模型版本、快照指纹、过程与指标，`content_sha256` 覆盖整个 `content_json`；`supersedes_product_id` 为可空自引用，非空时目标须已签发、同流域、属于不同预报且尚未被替代；部分唯一索引使每个被更正产品至多有一个直接后继（只允许新行指向链尾）；无 UPDATE/DELETE 或“已更正”覆写，旧产品字节和哈希不变 |
| `audit_logs` | `occurred_at`, `actor_user_id?`, `actor_label`, `actor_role`, `action`, `entity_type`, `entity_id`, `from_state?`, `to_state?`, `reason?`, `details_json?`, `request_id`, `prev_hash?`, `entry_hash?` | `actor_user_id` 可空仅用于 `system`/调度；`action` 例：`SCHEME_ACTIVATED`, `SCHEME_DEACTIVATED`, `SCHEME_ROLLED_BACK`, `FORECAST_REQUESTED`, `FORECAST_SUCCEEDED`, `FORECAST_FAILED`, `FORECAST_REPLAYED`, `FORECAST_RETURNED`, `PRODUCT_ISSUED`, `PRODUCT_CORRECTION_ISSUED`, `QC_ALERT_ACKNOWLEDGED`；更正审计的实体是新 `product_id`，`details_json` 记 `supersedes_product_id` 与原预报 ID；追加写，无业务更新/删除接口；与触发它的状态迁移同事务；多态 `entity_type/entity_id` 不设破坏历史的级联外键 |

**支撑技术表（不计入核心领域，但实现需要）**：`idempotency_records(key,user_id,route,request_hash,response_status,response_body_json,created_at)` 保存幂等重放结果；`alert_deliveries(alert_id,channel,attempted_at,delivered_at,status)` 记录通知重试；`sessions` 或等价令牌撤销表满足 NFR-04。它们不得成为绕过领域约束的后门。

## 3. 关系与基数

- `basins 1─N events`；`basins 1─N schemes`。`stations 1─N observations`、`events 1─N observations`、`events 1─N data_batches`、`data_batches 1─N qc_alerts`。
- `param_sets 1─N schemes`、`model_versions 1─N schemes`：一个方案引用恰好一个参数集版本和一个模型版本；同一版本可供多个方案复用。
- `schemes 1─N forecasts`、`input_snapshots 1─N forecasts`：预报每次只引用一个方案配置与一个输入快照；方案后续停用不改写历史预报的版本含义；重放也产生新的预报行，并 `replay_of_forecast_id` 指向原预报。
- `forecasts 1─N forecast_points`、`forecasts 1─0..1 forecast_metrics`、`forecasts 1─0..1 products`：只有成功的预报可有完整点集/指标；只有签发后才有产品，未签发查询返回 409/404 或前端隐藏入口。
- `products O─N users(issued_by)`；一个新产品至多通过 `supersedes_product_id` 指向一个既有正式产品，一个被更正产品至多有一个直接后继，沿引用形成 `P1→P2→P3` 的线性更正链；首次签发与更正均保留各自行。
- `audit_logs` 多态引用任意实体，不因业务删除而消失（事实上已签发产品/黄金观测/审计不删除）。

## 4. 核心业务不变式

1. **I1 唯一溯源链。** 每个已签发产品 → 唯一预报 → 提交时唯一方案定义与其唯一 `param_set(name,version)`、`model_version(name,version)` → 唯一输入快照；签发内容保存这些标识与快照/内容哈希。任一环节不能指向“当前活动方案”之类的可变别名。
2. **I2 快照与版本冻结。** 输入快照、冻结参数集、注册模型版本、方案定义与签发产品均不可原地修改；新需求产生新版本/新快照/新预报/新更正产品。回放必须用显式快照，不偷换当前活动方案。
3. **I3 单活动方案。** 每个流域至多一个活动方案；激活、停用、回滚由同一事务更新状态+递增修订号+写审计，失败整体回滚。切换旧活动为 `inactive` 不删除。
4. **I4 签发门槛。** 仅认证的值班长可签发；任务必须 `succeeded`、草稿未签发且输入/结果完整；草稿、失败、已退回或已签发对象不得产生第二份产品。预报员/巡检员尝试返回 403；不满足状态返回 409；重复同幂等请求返回原产品。**更正**须由另一条 `succeeded` 草稿携带 `supersedes_product_id`，目标须存在且已签发、同流域、不是本预报且为链尾；不合法目标不产生任何产品、状态迁移或审计。只新增新产品与新预报的 `issued` 迁移，不能修改旧预报/产品。
5. **I5 审计同源。** 关键动作与审计同事务追加；业务表未提交则无审计，审计失败则动作回滚。无修改/删除审计的应用路径；可选哈希链用于发现外部直改。
6. **I6 原始观测不可污染。** 原始值/解析前字节可追溯；质控只标记与告警，不清洗原表；异常批次隔离且不得作为正式预报来源。以后若修订资料须新批次和新快照并留理由。
7. **I7 可复现。** 相同规范输入数组、状态初值、冻结参数、模型版本的确定性计算得到相同结果；黄金回归以全精度冻结 DC 为参照，下降严格大于 0.01 即失败。
8. **I8 幂等与合法状态。** 相同用户+路由+幂等键+相同载荷返回同一结果；同键不同载荷 409；任务只允许 `queued→running→succeeded|failed`，`failed` 可创建新重试任务但不能被签发；不能让失败任务伪装为成功或输出半截点集。

## 5. 状态机

```mermaid
stateDiagram-v2
  [*] --> queued: 创建预报/幂等校验通过
  queued --> running: 执行器原子领取
  running --> succeeded: 结果与指标同事务提交
  running --> failed: 异常脱敏、持久化失败
  succeeded --> draft: 可复核草稿
  draft --> returned: 值班长退回并留意见
  draft --> issued: 值班长签发并生成产品
  issued --> [*]
```

说明：`task_status` 与 `publish_status` 分列：任务成功时 `publish_status=draft`；`returned/issued` 属于签发生命周期，不反写任务执行状态。签发只进不出；更正必须由值班长对一条**新的**成功草稿调用签发入口并显式提交被更正产品 ID，自动生成或重放预报都不会沿用旧链接。提交后仅新预报的 `publish_status` 由 `draft→issued`，新产品 `supersedes_product_id` 指向旧链尾，并写 `PRODUCT_CORRECTION_ISSUED`；旧预报仍 `issued`、旧产品仍可读取且字节与哈希不变。之后更正须指向刚生成的新产品，不能分叉。方案状态：`draft`（登记未启用）→`active`；`active`→`inactive`（停用/被切换）；`inactive`→`active`（回滚或重新启用，`first_activated_at` 非空时审计动作记回滚）。`draft` 方案定义不可编辑；需要改配置则新建方案。

## 6. 关键不变量落到数据库/服务

- 主键/唯一约束、`CHECK`、外键开启并配合服务层明确错误码；部分唯一索引保证单活动方案；`products.forecast_id UNIQUE` 防双签发。`products(supersedes_product_id)` 自引用外键配合 `UNIQUE(supersedes_product_id) WHERE supersedes_product_id IS NOT NULL` 防止一个目标被并发地直接更正两次；服务层先校验目标为同流域且属于不同预报的已签发链尾，再将约束冲突映射为稳定错误码。唯一索引只防重复直接后继，服务层禁止新建自环/历史指向；因目标须已存在且每行只插入不改写，引用方向始终指向更早签发的产品。
- 启动迁移只建结构/登记静态版本，不自动改动黄金文件；状态迁移用条件 `UPDATE ... WHERE status=:expected`（乐观并发），受影响行数必须为 1。
- 审计由领域命令在同一事务写；API 不暴露通用 SQL/审计写接口。若管理员直改数据库，哈希链/外部备份可发现，但本期不宣称能阻止数据库超级用户。
- 查询未签发产品返回 409 `PRODUCT_NOT_ISSUED`；未知 ID 返回 404 `RESOURCE_NOT_FOUND`。签发时更正目标不存在或未签发返回 404 `RESOURCE_NOT_FOUND`；目标已被替代（含并发失败者）返回 409 `PRODUCT_ALREADY_SUPERSEDED`；目标跨流域或属于本预报返回 409 `CORRECTION_TARGET_INVALID`。HTTP 码的完整约定见 [OpenAPI](../openapi.yaml)。

**更正实现验收（尚未实现，不得写成已通过）**：在服务/Repository 集成测试中验证普通首次签发、有效更正与连续更正；缺失/未签发/跨流域/同预报目标拒绝且无副作用；两连接并发更正同一链尾仅一条提交；原产品两字段与响应字节不变；更正哈希覆盖引用；相同幂等键同载荷返回首次结果不重复审计，同键异载荷 409；沿引用只能查到一条线性链且每个新预报恰有一个产品。OpenAPI 结构断言用于防契约回退，但不能代替这些运行时测试。

## 7. 图源：Mermaid ER 源码

```mermaid
erDiagram
  BASINS ||--o{ EVENTS : contains
  BASINS ||--o{ SCHEMES : configures
  STATIONS ||--o{ OBSERVATIONS : measures
  EVENTS ||--o{ OBSERVATIONS : has
  EVENTS ||--o{ DATA_BATCHES : imported_as
  DATA_BATCHES ||--o{ OBSERVATIONS : supplies
  DATA_BATCHES ||--o{ QC_ALERTS : raises
  PARAM_SETS ||--o{ SCHEMES : binds
  MODEL_VERSIONS ||--o{ SCHEMES : executes
  SCHEMES ||--o{ FORECASTS : launches
  INPUT_SNAPSHOTS ||--o{ FORECASTS : freezes_input
  FORECASTS ||--|{ FORECAST_POINTS : produces
  FORECASTS ||--o| FORECAST_METRICS : summarizes
  FORECASTS ||--o| PRODUCTS : issued_as
  FORECASTS ||--o{ FORECASTS : replay_of
  USERS ||--o{ FORECASTS : requests
  USERS ||--o{ SCHEMES : registers
  USERS ||--o{ PRODUCTS : issues
  PRODUCTS |o--o| PRODUCTS : supersedes
  AUDIT_LOGS }o--o| USERS : actor
```

> 图的布局只表达关系；`audit_logs` 对业务的引用是多态逻辑引用，不画数据库级外键线。用户、通知投递、幂等记录等支撑表不全部画出。

## 8. v0.2.0 功能增量注记（2026-12-27）

> 保留以上 v2.0 领域基线原文。以下仅补记后续增量实现，不表示报告已重发或重新验收。

- **调度是有状态的方案聚合。** `scheme_schedules` 持久化方案（manual 模式不生成调度行）的配置、下一次到期/输入游标、状态与终止原因；`schedule_runs` 记录每个到期槽位是 created 或 skipped，created 关联唯一业务预报。只有激活方案被轮询；状态包含等待/到期推进/前序未完成等待、blocked（前序终态失败）与 exhausted（输入耗尽）。每个调度任务仍是既有 `forecasts`/`input_snapshots` 聚合，不新增另一套预报生命周期。
- **滚动与失败语义为显式不变量。** 下一段仅在前序成功且存在后继输入时由 `state_end` 接续并冻结新快照；前序非终态不越级；前序失败不因游标到末尾而误判耗尽，而是 blocked；调度终态失败通知沿用既有通知落盘通道，不宣称新增外部通道。调度无公共“重置游标”接口，不能靠直接改库替代受审计的业务流程。
- **初态校正保留审计历史。** 值班长仅可对 queued 预报提交七状态量完整新值和原因；服务生成新的不可变快照并替换任务引用，旧快照保留；`initial_state_adjustments` 记录版本、前后值、操作者、原因、快照标识与幂等关系，业务命令同事务追加 `FORECAST_INITIAL_STATE_ADJUSTED` 审计。任务一旦被模型认领即不可校正；此能力只覆盖排队初始状态，不是任意参数编辑、运行中替换或签发/更正流程的改变。
- **口径。** 初版增量先完成本地自动化与静态验证；原增量提交 `ee757b9` 随后推送并通过 GitHub Actions `verify` 与 `container-build-and-http`，其中后者走既有的真实 HTTP 黄金路径，不等于新增调度/校正 UI 的浏览器 E2E。实际范围、远端结果和仍未覆盖项见[测试报告第 9 节](测试报告.md)；数据继续单机 SQLite 单实例，不构成分布式调度、高可用、生产 SLA 或外部通知验收。旧第 6 节中“更正实现验收”等历史表述保留当时语境，本注记不据此宣称新增 E2E 已验证。

## 9. v2.2 课件对齐补强注记：方案受控删除

> 以上 v0.1/v0.2.0 基线保留。以下为对照课程第四讲 M4“方案增删与切换”补齐的受控删除；当前验证口径见[测试报告第 10 节](测试报告.md)，不把本注记写成冻结正文原本已有 DELETE。

- **删除是方案聚合的墓碑事件，不是物理删除。** `scheme_deletions(scheme_id PK/FK→schemes, deleted_by FK→users, deleted_at, reason, request_id)` 每个方案至多一条，`scheme_id` 外键防止悬空引用；数据库触发器禁止更新或删除墓碑。删除同时追加 `SCHEME_DELETED` 审计（`entity_type=scheme`、`from_state` 为原 draft/inactive、`to_state=deleted`，含操作者、原因、方案/修订/模型/参数版本快照与请求号）；不删除 `schemes`、`scheme_revisions`、既有预报、快照、调度槽位或审计历史。
- **生命周期前置条件。** 仅管理员可发 `DELETE /api/v1/schemes/{scheme_id}`，带必填原因与幂等键。`active` 状态返回 409 `STATE_CONFLICT`，应先走正常停用；即使 draft/inactive，只要存在任一引用该方案的 `forecasts` 或 `schedule_runs` 也拒绝删除并返回引用计数。这些方案应停用保留，不得靠删除隐藏已投入使用的历史。对 draft/inactive 且无预报、无调度槽位的方案才允许写墓碑。
- **删除后读模型与不变量。** 普通方案列表/详情/调度读取、新预报创建可选方案与再次删除均以不存在的可见性处理已墓碑方案；其原行仍可供内部审计、备份恢复与引用追溯。删除命令使用 `BEGIN IMMEDIATE`、幂等记录与追加审计同一事务，同键同载荷重放首次响应，同键异载荷冲突；墓碑、修订的不可更新/删除保护与审计哈希链一并验收。不存在“撤销删除/恢复隐藏”的公共命令，需要新方案时另登记新方案 ID。
- **验证与边界。** `tests/test_scheme_delete.py` 3 项覆盖墓碑/幂等/审计链/触发器、RBAC 与输入校验、活动/有预报方案拒绝并保留引用；契约新增管理员 `deleteScheme` 并纳入轻量 RBAC 校验。工作台管理员删除入口未做新增真实浏览器 E2E；不宣称物理安全擦除、GDPR 删除、跨环境同步或生产高可用。实现见 `src/qinghe/governance.py::delete_scheme`、`src/qinghe/api.py::scheme_delete` 与 `src/qinghe/storage.py`。

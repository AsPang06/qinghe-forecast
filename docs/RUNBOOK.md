# 青河流域洪水预报系统（二期）运行手册

> 文档编号 QH-OPS-029　|　版本 **v1.1**　|　适用：单机、单实例 SQLite 的教学与值班演示环境。
>
> 相关文档：[总结报告 v4.0](../report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf)、[测试报告](测试报告.md)、[SRS](SRS.md)、[总体架构](architecture.md)、[交付与验收记录](DELIVERY.md)。

## 1. 组成与运行边界

| 组件 | 入口 / 位置 | 职责 |
|---|---|---|
| App 与工作台 | `python -m qinghe.api`，默认 `127.0.0.1:8000`；工作台 `/ui/` | FastAPI 业务接口、会话与 RBAC、方案/预报/产品/质控/审计/监控；进程内运行预报、运维和调度 worker |
| 模型服务 | `python -m qinghe.model_service`，默认 `127.0.0.1:8001` | 独立进程与作业库；以共享内部令牌保护；只接收版本引用、输入数组和初态 |
| 应用库 | `QINGHE_APP_DB_PATH`，默认 `var/qinghe-app.sqlite3` | 业务状态、快照、产品、审计、通知箱、调度与删除墓碑；SQLite/WAL、外键与触发器保护关键事实 |
| 模型作业库 | `QINGHE_MODEL_DB_PATH`，默认 `var/qinghe-model.sqlite3` | 模型作业与计算结果，由模型服务独占写入 |
| 运行日志 | `QINGHE_LOG_DIR`，默认 App 库同目录的 `logs/` | `access.jsonl` 与 `model-calls.jsonl`，UTF-8 JSON Lines |
| 通知记录 | `QINGHE_NOTIFICATION_LOG_PATH` | 签发、更正、退回、质控告警等事件的本地投递记录，与诊断日志分离 |
| 质控收件目录 | `QINGHE_QC_INBOX_DIR` | 运维线程按间隔吸收隔离来报；问题批次不进入正式计算输入 |

应用进程与模型服务均为单实例。系统不支持多副本共享同一组 SQLite、多节点高可用或分布式调度；预报队列、调度游标与任务状态持久化于 SQLite，进程重启后按已保存状态恢复。

## 2. 启动与配置

运行环境为 Python 3.14.8，直接依赖固定于 [requirements.txt](../requirements.txt)，可复现环境见 [requirements.lock](../requirements.lock)；测试、覆盖率与 Ruff 等工具位于 [requirements-dev.txt](../requirements-dev.txt)，不进入运行镜像。

### 2.1 本机原生双进程

```powershell
# 终端 A：模型服务
Set-Location '<仓库根目录>'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<高熵内部令牌>'
python -X utf8 -m qinghe.model_service
```

```powershell
# 终端 B：应用与工作台
Set-Location '<仓库根目录>'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<与模型服务相同的值>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 个字符的本地引导口令>'
$env:QINGHE_MODEL_URL = 'http://127.0.0.1:8001'
python -X utf8 -m qinghe.api
```

- App 与模型服务必须使用相同的 `QINGHE_INTERNAL_TOKEN`；模型服务缺少令牌时拒绝启动。
- 首次启动设置 `QINGHE_BOOTSTRAP_PASSWORD` 时创建 `forecaster`、`chief`、`admin`、`inspector` 四个演示账号，口令相同。账号已存在后修改该环境变量不会重置口令。公开部署前必须使用高强度随机凭据与正式账号管理。
- 默认只绑定回环地址。对共享网络开放前必须配置 TLS / 反向代理、访问控制与凭据轮换。
- 服务就绪后访问 `http://127.0.0.1:8000/ui/`，用 `curl.exe -fsS http://127.0.0.1:8000/health` 检查依赖健康状况。
- `scripts/smoke_day28.py` 用于隔离的本地/HTTP 黄金路径验证；`scripts/demo_r4_rollout.py` 演示管理员登记参数集新版本、灰度/晋升/回滚与模型服务校验；`scripts/ui_smoke_day28.mjs` 使用 Node.js 与无头 Edge 验证基础工作台；`scripts/ui_smoke_uc3_review.mjs` 验证历史场次回放、对比区与两类 CSV 导出；`scripts/ui_smoke_r6.mjs` 验证自动调度游标、排队初态校正与受控删除控件及其权限/错误路径。复跑时可为脚本指定新的工作目录或结果文件，避免覆盖已有证据。

### 2.2 Docker Compose

仓库提供 [compose.yaml](../compose.yaml) 与 [Dockerfile](../Dockerfile)，包含 `model-service` 与 `backend` 两个服务、健康检查、只读根文件系统、非 root 用户及命名数据卷：

```powershell
$env:QINGHE_INTERNAL_TOKEN = '<高熵内部令牌>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 个字符的本地引导口令>'
docker compose up -d --build
docker compose ps
```

- Compose 文件中的内置默认凭据只用于本机演示；可通过上述环境变量或同目录 `.env` 覆盖。不要把 `.env` 提交到版本库。
- 应用数据库、模型数据库、收件目录与日志位于命名卷 `app-data` 和 `model-data` 中。若使用默认 `docker compose up -d` 而未设置引导口令，容器会按 Compose 默认值创建演示账号。
- 如需并排运行另一组实例，可使用独立项目名与回环端口，互不影响：

```powershell
$env:QINGHE_HTTP_PORT = '18000'
docker compose -p qinghe-local-alt up -d --build --wait
docker compose -p qinghe-local-alt ps
```

- `-p` 只选择项目，不会停止其他项目。端口绑定失败时，用 `docker ps -a`、`docker compose -p <项目名> ps -a` 确认占用者；确认需要停用旧项目后执行 `docker compose -p <旧项目名> down`。不要随意追加 `-v`/`--volumes`，否则会删除命名卷中的演示数据。

### 2.3 配置项

| 变量 | 默认值 | 说明 / 约束 |
|---|---|---|
| `QINGHE_INTERNAL_TOKEN` | 无 | App 与模型服务共享令牌，两端一致且非空 |
| `QINGHE_BIND_HOST` / `QINGHE_PORT` | `127.0.0.1` / App `8000`、模型 `8001` | 两个进程分别读取；本机同时启动时不要给两者设置同一个 `QINGHE_PORT` |
| `QINGHE_LOG_LEVEL` | `info` | uvicorn 日志级别 |
| `QINGHE_MODEL_URL` | `http://127.0.0.1:8001` | App 调用模型服务的地址；Compose 中为 `http://model-service:8001` |
| `QINGHE_APP_DB_PATH` / `QINGHE_MODEL_DB_PATH` | `var/qinghe-app.sqlite3` / `var/qinghe-model.sqlite3` | 两库路径；备份时应同时包含 |
| `QINGHE_LOG_DIR` | App 库同目录下 `logs/` | 访问与模型调用日志目录，须可写；不替代通知日志 |
| `QINGHE_FORECAST_MAX_RETRIES` | `2` | 可重试失败的额外重试次数，非负整数；总尝试次数 = 1 + 该值 |
| `QINGHE_FORECAST_RETRY_BACKOFF_SECONDS` | `0.25` | 退避基数，必须大于 0；第 n 次失败后等待 `基数 × 2^(n−1)` |
| `QINGHE_FORECAST_POLL_INTERVAL_SECONDS` | `0.05` | 预报 worker 轮询间隔，必须为正数 |
| `QINGHE_FORECAST_WORKER_ENABLED` | 启用 | 设为 `0`/`false`/`off`/`no` 可停用预报 worker；停用期间任务留在队列 |
| `QINGHE_OPERATIONS_WORKER_ENABLED` / `QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS` | 启用 / `5.0` | 控制运维线程及轮询间隔；停用后通知重试等动作不推进 |
| `QINGHE_SCHEDULE_WORKER_ENABLED` | 启用 | 控制自动调度线程；停用不影响人工起报与处理 |
| `QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS` | `5.0` | 调度轮询间隔，必须为正有限数 |
| `QINGHE_QC_INBOX_DIR` / `QINGHE_NOTIFICATION_LOG_PATH` / `QINGHE_NOTIFICATION_WEBHOOK_URL` | 未配置 / 未配置 / 空 | 质控收件、通知记录与外部 webhook；未配置 webhook 时仅做本地投递 |
| `QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL` | 空 | 企业微信群机器人 webhook（`?key=…`）；仅从环境变量读取，日志/错误只记录脱敏地址；未配置时不启用 wecom 渠道 |
| `QINGHE_MONITORING_ROLLING_DAYS` | `7` | 日监控中滚动统计的历史天数，正整数；非法值在设置构造时失败 |
| `QINGHE_ACCURACY_GRADE_THRESHOLDS` | `0.90,0.70,0.50` | 甲/乙/丙三级精度等级的 DC 阈值（逗号分隔）；必须为三个有限数、严格递减且位于 `[0,1)`，否则启动失败；只影响展示字段 `accuracy_grade`，不改指标或冻结内核 |
| `QINGHE_HTTP_PORT` | `8000` | Compose 宿主机回环端口，仅影响容器映射 |

配置由 [settings.py](../src/qinghe/settings.py) 解析；非法整数或非正退避在配置构造时失败，不静默夹取。修改环境变量后须重启对应进程。

超警预警阈值配置在 [configs/warning/thresholds.yaml](../configs/warning/thresholds.yaml)：`levels` 按阈值升序定义警戒流量（默认 500 m3/s）与保证流量（默认 900 m3/s，对应 `data/golden/防汛特征值.csv`），字段含 `code/name/threshold/severity/message`；可由环境变量 `QINGHE_WARNING_THRESHOLDS_PATH` 指向自定义文件；启动时校验阈值正数且严格递增、级别代码不重复、指标仅 `flow_m3s`，非法配置阻止启动。预报成功时按达到的最高阈值级别生成 `flood_warnings` 并写入通知箱；所有角色可在监控页“超警预警”面板查看，仅巡检员可确认并写 `FLOOD_WARNING_ACKNOWLEDGED` 审计。

质控规则阈值不在环境变量中，而在 [configs/qc/rules.yaml](../configs/qc/rules.yaml)：`rules.range_violation.limits` 为各列闭区间 `[min,max]`，`rules.jump_violation.thresholds` 为与同列上一有效值的最大允许绝对差；越界或突变的 token 保留原始值、隔离且不参与模型计算，产生 P1 质控告警。启动时会校验区间 `min ≤ max`、阈值非负、列名存在、严重级别合法与时段一致，非法规则阻止启动。旧库缺少 `jump_violation` 的 `qc_alerts` CHECK 约束会在初始化时原地迁移并保留历史告警。

## 3. 健康检查、监控与日志

### 3.1 `/health`

`GET /health` 无需业务会话，返回总体状态 `status` 与检查项 `checks`：

- `database`：应用数据库可用性与完整性探活。
- `param_registry`：冻结参数/模型版本注册表状态。
- `model_service`：模型服务可达性与健康。
- `notification_delivery`：通知投递健康，存在待重试或失败时如实反映。
- `runtime`：`pid`、`uptime_seconds`、`active_threads`、`app_db_bytes`、`disk_free_bytes`，属于当前进程即时快照，重启重算。
- `http_requests`：`total_requests`、`status_classes`、`avg_duration_ms`、`p95_duration_ms`、`max_duration_ms`；仅统计当前进程启动后请求并保留最近 500 个样本，用于排障，不是持久 APM 或容量 SLA。

任一检查非 `ok` 时总体为 `degraded`。模型服务不可达或通知失败时应按分项定位，不能只看进程是否存活。

业务日统计由 `GET /api/v1/monitoring/daily?date=YYYY-MM-DD` 提供，仅 `inspector` 与 `admin` 可访问。统计按 `Asia/Shanghai` 业务日汇总任务数、成功率、耗时、7 日滚动 DC、缺测与到达率等；没有合格观察分母时到达率为 `null`，工作台显示 `—`，不伪造为 0 或 100%。

### 3.2 JSONL 日志与请求关联

- `access.jsonl`：每个 HTTP 请求追加一条，字段包含 `ts`（UTC ISO）、`request_id`、`method`、`path`、`status`、`duration_ms` 等；不记录查询串、请求体、响应体、认证头、Cookie、口令或令牌。
- `model-calls.jsonl`：每次模型调用追加一条，包含 `forecast_id`、`attempt`、`model_request_id`、`outcome`、`duration_ms`、`error_code`、`retryable`、`will_retry` 等，可按任务核对尝试次数与终态。
- 排障时先看 `/health`，再用响应头 `X-Request-ID` 关联 `access.jsonl`，用 `forecast_id` 关联 `model-calls.jsonl`、任务详情、失败码与审计。应用错误为脱敏信封，不返回内部堆栈。
- 日志追加写入并由进程内锁串行化，**不包含轮转、压缩或保留策略**。长期运行应由外部日志系统配置轮转与留存；日志目录不可写时修复权限或路径。删除日志不会改变数据库中的审计与产品记录。

## 4. 日常运行

### 4.1 起报与有界重试

1. 预报员提交预报后，服务校验角色、方案状态、输入、参数版本与幂等键，先持久化不可变输入快照和 `queued` 任务，再返回任务编号。预报 worker 原子认领为 `running`，调用模型服务并在成功时保存过程线、指标、蓄水深与末状态；终态为 `succeeded` 或 `failed`。
2. 首次模型调用幂等键为 `qhm-{forecast_id}`，后续尝试为 `qhm-{forecast_id}-r{n}`，使每次重试作为独立、可追踪的请求。
3. 仅对带 `retryable=True` 的临时故障重试，如模型不可达、超时、暂时无法判定作业状态或模型作业超时。参数、输入、契约、令牌、快照或结果结构错误立即失败。
4. 每次尝试前持久推进 `attempt_count`；若任务已不在 `running` 或计数不符，服务以不可重试失败结束，防止并发覆盖终态。
5. 重试耗尽或不可重试错误都会进入明确 `failed` 终态并保留脱敏错误，不产生产品。人工恢复应先检查方案、输入和模型健康，再重新起报或用回放创建新草稿；人工重试创建新 `forecast_id`，不原地复活旧任务。
6. worker 优雅停止后不再安排下一次重试。重试预算用于有限瞬态故障，不提供无限重试或高可用承诺。

### 4.2 自动调度与游标

1. `daily` 与 `flood_season` 方案可配置 `local_time`（按 `Asia/Shanghai`）、数据源 `source_event_id` 与 `lead_periods=1..n_periods`；`flood_season` 还要求同年有效且 `flood_start < flood_end` 的 `MM-DD`。`manual` 方案不能携带调度配置。
2. 调度 worker 默认随 App 启动，仅在到期时以事务创建 `queued` 预报与 `schedule_runs` 槽位；实际计算仍依赖预报 worker 与模型服务。只有 `active` 方案可被选中。
3. 所有已登录角色可通过 `GET /api/v1/schemes/{scheme_id}/schedule` 或工作台「查看调度游标」查看定义、`next_due_at`、`next_offset`、状态与 `terminal_reason`。系统没有任意重置游标的公开接口。
4. 滚动规则：前序 `queued`/`running` 时等待；前序 `succeeded` 后以其 `state_end` 与下一段输入推进；前序终态失败则调度进入 `blocked`（`PREDECESSOR_FAILED`），不跳过失败段；输入耗尽进入 `exhausted`（`INPUT_EXHAUSTED`），并保留通知与审计。
5. `blocked` 或 `exhausted` 时保留数据库、日志与任务结果，由维护者评估新建方案或人工起报。不要直接修改任务状态、调度游标或审计链。当前调度为单机进程内 worker、固定业务时区，不提供分布式锁或多实例 HA。

### 4.3 排队期初态校正

仅 `chief` 可对仍为 `queued`、尚未被认领的任务提交校正：工作台预报详情「初始状态」区或 `POST /api/v1/forecasts/{forecast_id}/initial-state`。请求须带 `Idempotency-Key`，请求体包含完整七键 `state0: {WU, WL, WD, S, QS, QI, QG}`（均为非负有限数）和至少 2 个字符的 `reason`，详见 [OpenAPI](../openapi.yaml)。

成功时系统创建新的不可变输入快照，把任务快照引用切到新版本，旧快照保留；详情记录版本、前值/后值、操作者、原因与新快照，并追加 `FORECAST_INITIAL_STATE_ADJUSTED` 审计。同键同载荷重放首次结果，同键异载荷冲突。任务已进入 `running`/终态、角色不符或参数非法时按契约拒绝。

校正不重启任务，也不阻止 worker 随后认领。任务窗口很窄时可在维护窗暂停预报 worker，或接受认领竞争返回 `409`；已 `running` 的任务不改初态，应按失败重提或回放处理。

### 4.4 复核、签发、更正与通知

- 仅 `succeeded` 草稿可由 `chief` 首次签发；签发冻结签发人、时间、意见、预报及版本引用与 `content_sha256`，产品只读。首次签发幂等重放返回首次产品并追加 `PRODUCT_ISSUED`。
- 退回须填写意见，记录 `PRODUCT_RETURNED` 并终止该草稿的签发资格，不产生产品；失败任务没有签发入口。
- 更正须由 `chief` 基于另一份新的成功草稿显式提供 `supersedes_product_id`。目标须存在、已签发、同流域、来自不同预报且为链尾；更正创建线性链尾并写 `PRODUCT_CORRECTION_ISSUED`，不修改原预报、原产品或既有审计。系统没有产品撤回/作废接口。
- 签发、更正、退回、质控告警与超警预警（`flood_warning`）等业务事件写入通知箱，再投递到本地通知 JSONL、配置的通用 webhook 或企业微信群机器人（`wecom`）。投递失败不回滚已提交业务，但体现在通知状态与健康检查中，由运维线程按间隔重试；企业微信渠道已做实网联调，短信或政务网关仍未实网联调。

### 4.5 历史场次回放、只读对比与误差分析导出（课程 UC3 历史场次复盘）

1. **历史场次回放**：`forecaster` 在工作台预报区选择历史事件、方案与起报参数，发起回放（`POST /api/v1/forecasts/{forecast_id}/replay`），系统创建新草稿任务并保留 `replay_of_forecast_id`，不改原预报。只有 `succeeded` 的预报才会生成过程线、指标与可复盘数据。
2. **只读对比**：在工作台“历史场次复盘（课程 UC3）”对比区选择两条成功预报作为基线（`base`）与对比（`other`），点击“对比”。调用 `GET /api/v1/forecasts/compare`（`compareForecasts`），返回逐时段模拟差、指标差（`other − base`，保留 6 位小数）与各侧元数据。两条预报时间轴不一致返回 `409 timeline_mismatch`，观测基线不一致返回 `409 observed_baseline_mismatch`，同一条预报返回 `409 same_forecast`，未成功预报返回 `409 forecast_not_succeeded`。对比只读，不写库、不产生产品。
3. **导出逐时段 CSV**：在预报详情点击“导出 CSV”，调用 `GET /api/v1/forecasts/{forecast_id}/export`（`getForecastExport`），内容为成功预报的逐时段过程线。
4. **导出误差分析 CSV**：在对比区/预报详情点击“导出误差分析 CSV”，调用 `GET /api/v1/forecasts/{forecast_id}/error-analysis`（`getForecastErrorAnalysis`）。文件前半为 `period_index,timestamp,observed_q_m3s,sim_q_m3s,error_q_m3s,abs_error_q_m3s,relative_error_pct` 逐时段残差（缺测留空），空行后为 `metric,value` 指标汇总与 `na_reason` 行。导出只读，不写库。
5. 对比与两类导出对 `forecaster`/`chief`/`admin`/`inspector` 四个已登录角色只读开放；浏览器 E2E 复跑见 `node scripts/ui_smoke_uc3_review.mjs`，本机验证结果与截图见 [`_evidence/forecast-review/`](../_evidence/forecast-review/README.md)（`checks=23 screenshots=1`）。逐时段 CSV 导出与误差分析导出不写审计、不触发通知。当前不提供 Excel/XLSX 导出、跨事件对比或持久化对比结果。

### 4.6 受控删除未使用方案

仅 `admin` 可通过工作台「删除未使用方案」或 `DELETE /api/v1/schemes/{scheme_id}` 删除方案，须带 `Idempotency-Key` 和 JSON 请求体 `{"reason":"至少两个字符"}`。规则：

- 只允许删除未使用的 `draft`，或已停用且没有预报、没有调度槽位的 `inactive` 方案；活动方案须先停用，存在历史引用返回 `409 STATE_CONFLICT`。
- 成功时在同一事务写入 `scheme_deletions` 墓碑与 `SCHEME_DELETED` 审计，不物理删除方案、修订、预报或审计；普通查询不再返回该方案，重复删除为 `404`。
- 同键同载荷重放首次结果，不产生第二份墓碑；同键异载荷返回 `409 IDEMPOTENCY_KEY_REUSED`。删除不可撤销，只能通过整库备份恢复；不要直接操作数据库删除记录。

### 4.7 参数集版本登记与灰度/回滚

系统提供“参数集新版本只追加登记 → 按活动方案灰度 → 晋升或回滚”的管理员运维链路；模型代码/结构只在应用启动时只读登记，**运行期不提供模型代码或结构注册**。该能力为单机任务级参数集版本分配，通过 API 操作，不做实例级或分布式流量路由。

1. **运行期登记参数集新版本（仅 `admin`）**：`POST /api/v1/param-sets`，须带 `Idempotency-Key`，JSON 请求体 `{"yaml_text":"<完整参数集 YAML 文本>","reason":"至少两个字符"}`。YAML 须包含 `name`（`[A-Za-z0-9_-]{1,64}`）、版本（仅三段数字 `x.y.z`）、`parameters` 与可选 `provenance`，且严格只含新安江 16 个参数；服务端校验有限数、物理下界与结构范围并计算 SHA-256。成功返回 `201`，响应头 `Location` 指向 `/api/v1/param-sets/{name}/{version}`，写 `PARAM_SET_REGISTERED` 审计；YAML 原文与哈希进入 `param_set_artifacts`（`source=runtime`），`param_sets` 只读且无状态字段。
   - 同键同载荷重放返回首次结果（`201` + `Idempotency-Replayed: true`），不重复登记；同键异载荷返回 `409 IDEMPOTENCY_KEY_REUSED`。
   - 只要 `(name, version)` 已存在即返回 `409 VERSION_CONFLICT`，同名新版本可追加，不覆盖或删除已登记版本；非法 YAML/名称/版本返回 `422`。
   - 查询：`GET /api/v1/param-sets` 与 `GET /api/v1/param-sets/{name}/{version}` 仅 `admin` 可读；数值参数不向非管理员下发。新版本无需重启即可用于后续灰度或方案绑定。
2. **发起灰度（仅 `admin`，仅活动方案）**：`POST /api/v1/schemes/{scheme_id}/rollouts`，须带 `Idempotency-Key`，请求体：

   `{"target_model_name":"xaj","target_model_version":"<已登记模型版本>","target_param_set_name":"<参数集名>","target_param_set_version":"<x.y.z>","canary_percent":1..99,"reason":"..."}`

   成功返回 `201` 与灰度记录（`rollout_id`、`status=canary`、`canary_percent`、基线/目标绑定与 YAML 指纹等）；同一方案同时只允许一个 `canary` 灰度，重复发起返回 `409 STATE_CONFLICT`（数据库部分唯一索引兜底）。
3. **调整比例、晋升、回滚（仅 `admin`）**：
   - `POST /api/v1/rollouts/{rollout_id}/canary`：请求体 `{"canary_percent":1..99,"reason":"..."}`，仅 `canary` 状态可用，新比例必须不同；写 `ROLLOUT_PERCENT_CHANGED` 审计。
   - `POST /api/v1/rollouts/{rollout_id}/promote`：请求体 `{"reason":"..."}`，仅 `canary` 状态可用；把方案绑定切到目标模型/参数集版本、生成新方案修订与 `ROLLOUT_PROMOTED` 审计，状态置 `promoted`，不需要也不允许先调到 100%。
   - `POST /api/v1/rollouts/{rollout_id}/rollback`：请求体 `{"reason":"..."}`。`canary` 阶段回滚只终止灰度、方案绑定不变（不写新方案修订）；`promoted` 阶段回滚把方案绑定恢复为该灰度启动时冻结的基线版本、生成新方案修订；两者都写 `ROLLOUT_ROLLED_BACK` 审计并置 `rolled_back`。
   - 收紧/调整比例只影响之后新建的预报；`promoted`/`rolled_back` 均为一次性终态，换新幂等键再次 promote/rollback 返回 `409 STATE_CONFLICT`。操作失败或状态冲突时先查询灰度当前状态，不要反复重试或直接改库。
4. **分桶与版本冻结**：灰度期间新建预报按 `SHA-256(rollout_id + ":" + forecast_id)` 前 4 字节大端整数 `mod 100` 得 `bucket`；`bucket < canary_percent` 为 `canary` 组，冻结目标参数集版本与 YAML SHA-256；否则为 `control` 组，沿用方案当前绑定版本。两组分配都写入不可改删的 `forecast_rollout_assignments`（`forecast_id` 主键、`rollout_id`、`cohort`、`bucket`、`assigned_at`）；预报行同时冻结命中的模型/参数集版本与 YAML 指纹。调整比例、晋升或回滚不追溯改变既有预报与已签发产品。运行期版本的 YAML 原文与 SHA-256 随受保护任务载荷下发，模型服务再次校验名称、版本、哈希与 16 参数后才计算；内置磁盘参数集按只读文件校验（携带 YAML/SHA 时同样核对）。
5. **自动终止与受控删除**：方案停用，或同流域方案被新激活/新回滚取代时，原方案上仍为 `canary` 的灰度自动置 `rolled_back`，写 `ROLLOUT_ROLLED_BACK` 审计并在 `details.automatic` 标记 `true`、`end_reason` 记录 `SCHEME_DEACTIVATED`/`SCHEME_DISPLACED_BY_ACTIVATION`/`SCHEME_DISPLACED_BY_ROLLBACK`。已存在灰度历史的方案不可受控删除，返回冲突。
6. **查询（四个已登录角色只读）**：`GET /api/v1/schemes/{scheme_id}/rollouts`、`GET /api/v1/rollouts`（可选 `scheme_id` 过滤）返回 `{"items": [...], "total": n}`，`GET /api/v1/rollouts/{rollout_id}` 返回单条灰度记录；每条记录含 `base`（基线绑定与 YAML 指纹）、`target`（目标绑定与 YAML 指纹）、比例、发起/结束人与原因及状态。逐条预报的分桶分配（`cohort`、`bucket`、`rollout_id`）记录在该预报详情的 `rollout` 字段，而非灰度记录的 `assignments` 字段。参数集列表/详情查询限 `admin`。
7. **演示与复现**：在仓库根目录 `python -X utf8 scripts/demo_r4_rollout.py` 运行管理员 API 演示（独立临时应用库/测试客户端，演示登记新版本、起报基线、50% 灰度、调整比例、晋升/回滚与模型服务调用校验，不修改 `var/` 正式库）；日志见 [`report/build/r4-demo.log`](../report/build/r4-demo.log)。专项测试：`$env:PYTHONPATH='src;tests'; python -X utf8 -m pytest tests/test_r4_rollout.py -q`，日志 [`report/build/r4-rollout.log`](../report/build/r4-rollout.log)。使用真实服务时先按 §2 启动双进程，再用管理员会话调用上述 HTTP 接口；不要用管理员以外的角色或省略 `Idempotency-Key`。

## 5. 角色与权限

| 角色 | 主要权限 |
|---|---|
| `forecaster` | 查询当前用户、事件与站点序列、方案、预报与已签发产品；提交预报、发起回放、导出逐时段 CSV、只读对比与导出误差分析 CSV；不能签发、退回、校正、确认告警或管理方案 |
| `chief` | 退回草稿、首次签发、更正已签发产品、校正排队预报初态；可查看一般业务数据与调度游标，只读对比与导出两类 CSV；不能发起预报、管理方案、确认告警或查看审计列表 |
| `admin` | 查看已登记的 16 个模型参数（`K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X`）的参数集（`param_sets`，无状态字段）与审计；运行期登记新的只读参数集版本（原文与 SHA-256 冻结、不可改删），对活动方案发起/调整/晋升/回滚参数集灰度；登记、激活、停用、回滚、受控删除方案；查看质控告警与运行监控，只读对比与导出两类 CSV；不能签发、退回、校正初态或确认告警；公开契约不提供用户管理、修改/删除已登记参数集、运行期注册模型代码/结构或直接改业务记录接口 |
| `inspector` | 查询资料、预报、调度游标、已签发产品；唯一可确认质控告警的角色；可查看日监控与告警，只读对比与导出两类 CSV；不能签发、校正、管理方案或查看审计列表 |

`/health` 公开；监控日统计限 `inspector`/`admin`；审计列表限 `admin`。对比、逐时段 CSV 导出与误差分析 CSV 导出限四个已登录角色只读访问。所有写操作都经服务端 RBAC 与业务状态校验，越权返回 `403`，非法状态迁移返回 `409`。角色固定为 `admin`/`forecaster`/`chief`/`inspector`，不存在 `duty` 等别名。

## 6. 备份、恢复与重启

### 6.1 备份恢复演练

[scripts/backup_restore_drill.py](../scripts/backup_restore_drill.py) 用于**单机、静态来源、独立目录、随机回环端口**的端到端演练：校验源摘要；在备份与恢复前后执行 SQLite `integrity_check`、`foreign_key_check`、业务行摘要与审计哈希链校验；恢复后以 HTTP 读取历史产品、审计与告警，再新增预报并签发、追加通知，重启后回读并复核最终指纹。

脚本依赖两库、通知 JSONL 与通过 HTTP 冒烟的环境；来源、备份、恢复三个目录互不相同，备份与恢复目标应不存在或为空。请使用新的临时目录：

```powershell
Set-Location '<仓库根目录>'
$env:PYTHONUTF8 = '1'
python -X utf8 scripts/smoke_day28.py --work-dir _probe\closure_source --result-json _probe\closure_source\http-e2e.json
if ($LASTEXITCODE -ne 0) { throw 'smoke_day28 failed' }

python -X utf8 scripts/backup_restore_drill.py `
  --source-dir _probe\closure_source `
  --backup-dir _probe\closure_backup `
  --restore-dir _probe\closure_restore `
  --result-json _probe\closure_backup_restore.json
if ($LASTEXITCODE -ne 0) { throw 'backup_restore_drill failed' }
```

看到 `BACKUP_RESTORE_DRILL_OK` 后检查结果 JSON：`pass=true`，`source_fingerprint == snapshot_fingerprint`，并核对 `after_restore`、`after_restart` 与完整性字段。脚本只在失败路径写入 `failure` 字符串，成功结果可以不包含该键。演练使用公开的演示凭据，只适用于一次性隔离环境；恢复目录含数据与可用会话，不应公开分发。当前验证结果与限制见[测试报告 §8](测试报告.md)。

### 6.2 正式备份要求

- 维护窗内先暂停新起报/调度或停服务，避免直接复制活跃 WAL 文件导致不一致。脚本通过 SQLite online backup API 复制两库，再复制通知、日志、收件等非数据库文件；它不是多资产原子快照，不能直接指向生产库。
- 生产环境应另行实施加密备份、最小权限、异地保存、保留策略、定时调度、RPO/RTO 验证与失败告警；这些不在仓库脚本范围内。
- 升级前备份两库与通知文件并在副本演练；数据库结构升级使用幂等建表/迁移。不要手工改审计链、产品、墓碑或调度游标。

## 7. 常见故障处理

| 现象 | 排查与处理 |
|---|---|
| 启动即退出或配置错误 | 检查 `QINGHE_INTERNAL_TOKEN`、端口与数字型环境变量；非法配置会直接失败。确认模型服务和应用读取相同的令牌，且未在同一进程环境给两者设置相同 `QINGHE_PORT` |
| `/health` 的 `model_service` 失败 | 检查模型进程、`QINGHE_MODEL_URL`、防火墙与令牌；修复前起报会失败或任务失败，不要绕过健康直接签发 |
| 预报长时间 `queued` | 检查预报 worker 是否启用、模型服务是否可用、调度与 worker 日志；确认队列持久状态后恢复服务，不在数据库中手改任务 |
| 预报 `failed` | 读任务失败码和 `model-calls.jsonl`；不可重试错误修正输入/配置/模型恢复后重新起报或回放。不要改 `attempt_count` 或终态 |
| 调度 `blocked` / `exhausted` | 查看游标 `terminal_reason`、前序任务与输入片段；`blocked` 修复前序故障后评估人工起报，`exhausted` 补数据或新建方案；无公共游标重置接口 |
| 通知待重试或失败 | 检查本地通知目录权限与 `QINGHE_NOTIFICATION_WEBHOOK_URL` 可达性；确认 `QINGHE_OPERATIONS_WORKER_ENABLED`；已提交业务不会回滚 |
| 参数集登记/灰度操作返回 `409` | 参数集登记重复版本先核对 `(name, version)`，如需变更改用新版本号；灰度启动冲突先查询方案是否已有 `canary` 或方案是否仍为 `active`；对终态灰度 promote/rollback 属预期拒绝，可重新查询记录并用新键发起下一次灰度，不要改库或删除历史分配 |
| 端口被占用 | 用 `docker ps -a` 或系统端口工具确认占用者；Compose 并排实例使用独立 `-p` 与 `QINGHE_HTTP_PORT`。停旧项目前核对镜像、项目与卷，保留数据时不要删卷 |
| 日志或磁盘异常 | 检查 `QINGHE_LOG_DIR` 权限与磁盘剩余；日志不轮转，长期运行须外部轮转；磁盘或数据库检查失败时先停新任务再恢复备份 |
| 备份恢复失败 | 保留 `--result-json`、日志与现场目录，确认三个目录互不重叠且目标为空、SQLite 完整性正常；失败结果不得记作通过 |

## 8. 运行边界与安全

- 系统使用本地演示账号与回环地址，公开部署前必须配置强随机凭据、TLS / 反向代理、最小网络暴露与账号管理；不要提交 `.env`、真实凭据、本地数据库或用户数据。
- 产品、快照、审计与墓碑由数据库约束和触发器保护，但 SQLite 文件属主可绕过触发器；系统不宣称外部公证级防篡改。应用级审计、哈希链和受控删除是追溯机制，不等同电子签名或第三方审计。
- 当前实现面向单机演示；未提供生产自动定时备份、并发写入下的跨资产一致性、RPO/RTO、异地灾备、多节点高可用、跨浏览器矩阵、安全渗透、压力/容量/长稳验证，或短信/政务网关等真实第三方通知联调（企业微信群机器人已做真实值班群告警与时延演练）。详细验证范围与残余风险见[测试报告](测试报告.md)。

# 青河流域洪水预报系统（二期）运行手册

> 文档编号 QH-OPS-029　|　版本 **v1.0**　|　适用：单机、单实例 SQLite 的教学/值班演示环境。
> 相关文档：[总结报告 v2.2](../report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)、[测试报告](测试报告.md)、[SRS](SRS.md)、[总体架构](architecture.md)。本手册只描述当前交付物已实现的行为；未验证的生产能力不写作已通过。

## 1. 组成与运行边界

| 组件 | 入口/位置 | 说明 |
|---|---|---|
| App API 与工作台 | `python -m qinghe.api`，默认监听 `127.0.0.1:8000`；工作台 `/ui/` | FastAPI；提供会话、方案、预报、产品、质控告警、监控与审计；同进程内可启用预报、运维、调度后台线程 |
| 模型服务 | `python -m qinghe.model_service`，默认监听 `127.0.0.1:8001` | 独立进程、独立作业库；内部令牌保护。App 不直接改模型库 |
| 应用库 | `QINGHE_APP_DB_PATH`，默认 `var/qinghe-app.sqlite3` | 业务状态、快照、产品、审计、通知箱、调度与删除墓碑；SQLite/WAL 与触发器保护关键不可变记录 |
| 模型作业库 | `QINGHE_MODEL_DB_PATH`，默认 `var/qinghe-model.sqlite3` | 模型作业与计算结果；由模型服务独占写入 |
| 运行日志 | `QINGHE_LOG_DIR`，未设时为 App 库同目录的 `logs/` | `access.jsonl`、`model-calls.jsonl`；UTF-8 JSON Lines |
| 通知日志 | `QINGHE_NOTIFICATION_LOG_PATH` | 签发、更正、退回、质控告警等事件的本地投递记录，与诊断日志分开 |
| 质控收件目录 | `QINGHE_QC_INBOX_DIR` | 运维线程按间隔吸收隔离来报，问题批次不进入正式计算输入 |

两个进程均为单实例；不支持多副本共享同一组 SQLite，也不支持多节点高可用。预报队列与调度状态持久化在 SQLite，后台线程由进程内启动；进程退出后依持久化状态恢复。

## 2. 启动

运行依赖为 Python 3.14.8 与 [`requirements.txt`](../requirements.txt) 的锁定直接版本；可复现安装使用 [`requirements.lock`](../requirements.lock)。测试、覆盖率、Ruff 与报告工具在 [`requirements-dev.txt`](../requirements-dev.txt)，不进入运行镜像。

### 2.1 本机原生双进程

```powershell
# 终端 A：模型服务
Set-Location '<仓库根目录>'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<本地生成的高熵内部令牌>'
python -X utf8 -m qinghe.model_service
```

```powershell
# 终端 B：App
Set-Location '<仓库根目录>'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<与模型服务相同的值>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 字符的本地演示口令>'
$env:QINGHE_MODEL_URL = 'http://127.0.0.1:8001'
python -X utf8 -m qinghe.api
```

- `QINGHE_INTERNAL_TOKEN` 是 App 调用模型服务的必填共享令牌；`QINGHE_BOOTSTRAP_PASSWORD` 可选，设置时至少 8 字符，首次引导创建 `forecaster`、`chief`、`admin`、`inspector` 四个演示账号。首次引导后再次修改环境变量不会重置已有账号口令。
- 不要把真实口令或令牌提交、写入文档或日志。默认只绑定回环；对共享网络开放前必须配置正式凭据、TLS/反向代理与账号管理。
- 本机冒烟脚本 [`scripts/smoke_day28.py`](../scripts/smoke_day28.py) 会启动两个隔离 uvicorn 并退出；`--base-url http://127.0.0.1:8000` 可对已有服务运行 HTTP 黄金路径，重复运行时应更换 `--key-prefix`。
- 无头 Edge 工作台脚本为 `node scripts/ui_smoke_day28.mjs`；复跑时用 `QINGHE_EVIDENCE_DIR`、`QINGHE_UI_WORK_DIR` 指向新的输出目录，避免覆盖归档。该脚本验证的是既有基础路径，不代表新增控件已有浏览器自动化覆盖。

### 2.2 Docker Compose

仓库提供 [`compose.yaml`](../compose.yaml) 与 [`Dockerfile`](../Dockerfile)，配置内部令牌等环境变量后可执行：

```powershell
docker compose up -d --build
docker compose ps
```

服务定义曾在 Linux 托管 runner 上以 `--no-cache` 构建通过，两个服务健康且回环 HTTP 黄金路径通过；2026-12-28 又对当前工作树在本机 Docker 引擎执行 `--no-cache` 重新构建，两个服务达到 healthy，并用独立项目名和回环端口通过了黄金路径 HTTP 复验，以及自动调度、排队初态校正、受控删除的容器 HTTP 验收。记录见[本轮容器复验](../_evidence/current-tree-rerun-20261228/README.md)。容器证据是 HTTP 行为验证，仍不包含新增控件的真实浏览器点击，也不等于生产环境验收。容器内默认日志随 App 卷位于 `/data/logs/`，也可用 `QINGHE_LOG_DIR` 指定可写目录。

为避免与本机旧 Compose 项目或已占用端口冲突，复跑应使用独立项目名与回环端口，例如：

```powershell
$env:QINGHE_HTTP_PORT = '18000'
docker compose -p qinghe-revalidation up -d --build --wait
docker compose -p qinghe-revalidation ps
```

`-p` 只选定或创建该项目，不会停止其他项目。端口绑定失败时，先用 `docker ps -a` 和 `docker compose -p <旧项目> ps -a` 辨认占用者；确需停旧栈时执行 `docker compose -p <旧项目> down`，若要保留命名卷中的演示数据，不要加 `-v`/`--volumes`。若只查看到旧容器 `Exited (143)`，仍应先核对所属项目、镜像和卷，再决定是否停用或清理，不能把旧容器启动失败当作新项目验证通过。

## 3. 配置项

| 变量 | 默认 | 含义/约束 |
|---|---|---|
| `QINGHE_INTERNAL_TOKEN` | 无 | App 与模型服务共享的内部令牌，必须一致且非空 |
| `QINGHE_BIND_HOST` / `QINGHE_PORT` | `127.0.0.1` / `8000`（App）；`127.0.0.1` / `8001`（模型服务） | 两进程各自读取；同时启动时不要在同一环境中都给 `QINGHE_PORT` 设同一端口 |
| `QINGHE_LOG_LEVEL` | `info` | uvicorn 日志级别 |
| `QINGHE_MODEL_URL` | `http://127.0.0.1:8001` | App 调用模型服务的地址 |
| `QINGHE_APP_DB_PATH` / `QINGHE_MODEL_DB_PATH` | `var/qinghe-app.sqlite3` / `var/qinghe-model.sqlite3` | 两库路径，建议同时纳入备份 |
| `QINGHE_LOG_DIR` | App 库同目录下 `logs/` | 访问/模型调用日志目录，须可写；不替代通知日志 |
| `QINGHE_FORECAST_MAX_RETRIES` | `2` | 可重试失败的额外重试次数，非负整数；总尝试次数 = 1 + 该值 |
| `QINGHE_FORECAST_RETRY_BACKOFF_SECONDS` | `0.25` | 基础退避秒数，必须 > 0；第 n 次失败后等待 `基础 × 2^(n−1)` |
| `QINGHE_FORECAST_POLL_INTERVAL_SECONDS` | `0.05` | 预报 worker 轮询间隔，必须为正数 |
| `QINGHE_FORECAST_WORKER_ENABLED` | 启用 | 设为 `0`/`false`/`off`/`no` 可停用预报 worker；停用后任务留在队列，须另行处理 |
| `QINGHE_OPERATIONS_WORKER_ENABLED` / `QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS` | 启用 / `5.0` | 控制运维线程及轮询间隔；停用后通知重试等由运维线程承担的动作不推进 |
| `QINGHE_SCHEDULE_WORKER_ENABLED` | 启用 | 控制自动调度线程；停用不影响已创建任务的人工处理 |
| `QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS` | `5.0` | 调度轮询间隔，必须为正有限数；更短间隔会增加 SQLite 轮询频率 |
| `QINGHE_QC_INBOX_DIR` / `QINGHE_NOTIFICATION_LOG_PATH` / `QINGHE_NOTIFICATION_WEBHOOK_URL` | 未配置 / 未配置 / 空 | 质控收件、通知日志与外部 webhook；未配置 webhook 时只做本地投递，不声称第三方送达 |

配置由 [`src/qinghe/settings.py`](../src/qinghe/settings.py) 解析；非法整数或非正退避在构造配置时失败，不静默夹取。修改环境变量需重启进程，没有热加载。`.env` 模板或生产编排未因本轮文档整理而改变。

## 4. 健康、指标与日志

### 4.1 `/health`

无需业务会话即可探活。返回总体状态和分项：

- `checks.database`、`checks.param_registry`、`checks.model_service`、`checks.notification_delivery`：数据库、参数注册表、模型服务、通知投递健康。模型不可达或通知待重试/失败时如实显示，不能只看进程存活。
- `runtime`：`pid`、`uptime_seconds`、`active_threads`、`app_db_bytes`、`disk_free_bytes`；是当前进程即时快照，重启重算，不跨实例聚合。
- `http_requests`：`total_requests`、`status_classes`、`avg_duration_ms`、`p95_duration_ms`、`max_duration_ms`；仅当前进程启动后观察到的请求，保留最近 500 个样本。这是排障诊断值，不是容量 SLA 或持久 APM 时序。
- 任一检查非 `ok` 时总体为 `degraded`；应同时检查数据库、模型依赖、结果校验与通知投递。

基本探活：

```powershell
curl.exe -fsS http://127.0.0.1:8000/health
```

业务日统计仍由 `GET /api/v1/monitoring/daily?date=YYYY-MM-DD` 提供（仅 `inspector`、`admin`），按 `Asia/Shanghai` 业务日统计任务数、成功率、耗时、7 日滚动 DC、缺测与到达率等；没有合格观察分母时到达率为 `null`，界面显示 `—`，不伪造为 0 或 100%。健康快照不替代业务日统计，`/health` 本身不是业务权限接口。

### 4.2 JSONL 日志与排障

- `access.jsonl`：每个 HTTP 请求一条，字段含 `ts`（UTC ISO）、`level`、`logger=qinghe.access`、`event=http_request`、`request_id`（`req_…`）、`method`、`path`、`status`、`duration_ms`。只记方法与路由/状态/耗时，不记录查询串、请求体、响应体、认证头、Cookie、密码或令牌。
- `model-calls.jsonl`：`logger=qinghe.model_call`、`event=model_call`，含 `forecast_id`、`attempt`、`model_request_id`、`outcome`、`duration_ms`、`error_code`、`retryable`、`will_retry` 等，用于按任务核查模型调用尝试。
- 排查顺序：先 `GET /health` 看依赖与延迟；再按响应头 `X-Request-ID` 的 `request_id` 关联 `access.jsonl`，按 `forecast_id` 查 `model-calls.jsonl`、任务详情、失败码与审计。App 响应为脱敏错误信封，不向客户端暴露内部堆栈。
- 日志追加写入、进程内锁串行化；**没有内置轮转、压缩或保留策略**，长期运行前由运维配置外部轮转并留存现场。日志写失败不能破坏业务响应；目录不可写时先修权限/路径。删除日志不改变数据库审计或产品记录。

## 5. 预报任务、重试与自动调度

### 5.1 异步预报与失败重试

1. 预报员提交预报后，服务验证角色、方案状态、输入、参数版本与幂等键，先持久化不可变输入快照和 `queued` 任务再返回任务编号；预报 worker 原子认领为 `running`，调用模型服务并在成功时保存过程线、指标、蓄水深、末状态；终态为 `succeeded` 或 `failed`。
2. 首次模型调用幂等键为 `qhm-{forecast_id}`，第 n 次后续尝试为 `qhm-{forecast_id}-r{n}`，避免把新尝试误当成已受理的旧请求而得到旧结果。
3. 只有异常为 `ForecastFailure(retryable=True)`、仍有预算且 worker 未停止时才重试。可重试例子包括模型不可达、请求超时、暂时无法返回作业状态、无法判定合法性或模型作业超时；校验失败、请求被拒、缺少内部令牌、快照不可用、结果结构非法、业务数据不一致等立即失败。
4. 每次重试前持久推进 `attempt_count`；若任务已非 `running` 或计数不符合预期，以不可重试 `FORECAST_EXECUTION_FAILED` 结束，防止覆盖终态或并发结果。耗时与尝试次数可在任务详情、失败记录和模型调用日志核对；尝试次数不等于成功次数。
5. 重试耗尽与不可重试错误都将任务明确置为 `failed`，保留脱敏失败信息，不产生产品。人工恢复应先核对方案/输入/模型健康，再重新起报；可用回放从已有成功预报另建草稿。人工重试产生新 `forecast_id`，不原地复活失败任务，也不绕过签发。
6. worker 优雅停止后不再安排下一次重试。重试预算只针对有界瞬态故障，不是无限重试或高可用承诺；模型长时间不可达时先修依赖。

### 5.2 自动调度

1. `daily`、`flood_season` 方案可登记本地时间 `local_time`（按 `Asia/Shanghai`）、数据源场次 `source_event_id`、`lead_periods=1..n_periods`；`flood_season` 另要求同年 `flood_start < flood_end` 的 `MM-DD`。`manual` 方案不允许携带调度配置。调度线程默认随 App 启用，只负责在到期时创建 `queued` 预报与 `schedule_runs` 槽位，实际执行仍需预报 worker 和模型服务。
2. 管理员在方案登记/生命周期中维护并启用方案；只有 `active` 方案会被选中。激活后初始化游标。所有已登录角色可读 `GET /api/v1/schemes/{scheme_id}/schedule` 和工作台「查看调度游标」，查看 `next_due_at`、`next_offset`、状态和 `terminal_reason`；没有任意重置游标的公共接口。
3. 滚动规则：前序 `queued`/`running` 时等待；前序 `succeeded` 后才以其 `state_end` 与后继输入片段推进下一段；前序终态失败将调度置 `blocked`、`PREDECESSOR_FAILED`，不跳过失败段；输入耗尽置 `exhausted`、`INPUT_EXHAUSTED` 并留通知/审计。一个任务成功不代表整条链完成。
4. `blocked`/`exhausted` 时保留数据库、日志、任务结果并报告；由维护者评估按既有治理新建方案或人工起报。不要直接改审计链、调度游标或任务状态来“修复”。当前实现是单机、进程内 worker、固定业务时区，不包含分布式调度器、多 worker 或多节点高可用。

### 5.3 值班长校正排队期初态

1. 仅 `chief` 且 `task_status=queued`（尚未被认领）时可校正。工作台预报详情「初始状态」区或 `POST /api/v1/forecasts/{forecast_id}/initial-state`，带 `Idempotency-Key`，请求体含完整七个状态量 `state0: {WU, WL, WD, S, QS, QI, QG}`（均非负有限数）与至少 2 字符的 `reason`；详见 [OpenAPI](../openapi.yaml)。
2. 成功时创建新不可变快照并把 `queued` 任务的快照引用改为新版本，旧快照保留；详情/响应包含版本、前值/后值、操作者、原因、新快照，并追加 `FORECAST_INITIAL_STATE_ADJUSTED` 审计。同键同载荷重放首次结果，同键异载荷返回冲突；任务已 `running`/终态、越权或非法参数按错误码拒绝。
3. 校正不重置或重启任务，也不阻止 worker 随后原子认领。窗口很短时先在维护窗暂停预报 worker，或接受认领竞争时系统拒绝的 `409`。已经 `running` 的任务不改初态，应按失败重提或回放流程处理。

## 6. 日常巡检与角色协作

| 角色 | 可执行操作（以 [`validate_contract.py`](../tools/validate_contract.py) 的权限矩阵与实时校验为准） |
|---|---|
| 全部已登录角色 | 查询当前用户、事件与站点序列、方案与预报、预报导出、已签发产品、调度游标，退出登录 |
| `forecaster` 预报员 | 提交预报、发起回放；查看资料、任务结果与导出；不能签发、退回、校正初态或确认告警 |
| `chief` 值班长 | 退回草稿、首次签发、更正已签发产品；校正 `queued` 预报初态；查看一般业务数据；不能发起预报/调度管理/确认告警 |
| `admin` 管理员 | 查看参数集、登记/激活/停用/回滚/受控删除方案、查看审计、质控告警列表与运行监控；不能签发、退回、校正或确认告警。公开契约没有用户管理、修改参数集或直接改写业务记录的接口 |
| `inspector` 巡检员 | 查询并确认质控告警、查看运行监控；不能签发、校正、管理方案或查看审计列表 |

- `/health` 公开探活；监控日统计限 `inspector`/`admin`；审计列表限 `admin`。所有写操作经业务服务与 RBAC 校验，角色越权返回 403。
- 签发与更正：仅 `succeeded` 草稿可由 `chief` 签发（非法状态 409）；首次签发幂等重放返回首次产品并追加 `PRODUCT_ISSUED`。更正必须由 `chief` 用另一份新的成功草稿显式提供 `supersedes_product_id`：目标存在、已签发、同流域、不同预报且为链尾；成功写入 `PRODUCT_CORRECTION_ISSUED`。原预报、原产品与既有审计不改，查询导出只读冻结 JSON。系统没有产品撤回/作废接口，不要对外宣称支持撤回。
- 退回记录意见并终止该草稿的签发资格，不产生产品。失败任务无签发入口，须重新起报或用新草稿。
- 通知由业务事件驱动写入本地通知箱/JSONL；配置了 webhook 才尝试外部发送，失败计入健康与通知状态并受重试间隔约束，不回滚已提交业务事务。真实第三方 webhook、短信/政务网关未联调。质控告警由巡检员确认并追加审计，管理员与巡检员可查询；系统尚未实现实时校正（O1）、超警自动判别并通知（O2）、集合预报（O3）；O4 基础工作台已交付。
- 管理员删除方案：仅误登记未使用的 `draft`，或已停用且无预报/调度槽位的 `inactive`；已有引用回 `409 STATE_CONFLICT`。入口为工作台「删除未使用方案」或 `DELETE /api/v1/schemes/{scheme_id}`（仅 `admin`，`Idempotency-Key`，JSON `{"reason":"至少两个字符"}`）。成功返回 `action=SCHEME_DELETED`、`scheme` 与 `audit_id`，同事务写 `scheme_deletions` 墓碑与追加审计，不物理删除历史；普通查询隐藏、再次删除为 404，`SCHEME_DELETED` 可由管理员在审计中检索。同键同载荷重放不产生第二份墓碑，同键异载荷 409。删除后普通 API 不可恢复，只能从备份恢复整库。

## 7. 备份、恢复与重启

仓库脚本 [`scripts/backup_restore_drill.py`](../scripts/backup_restore_drill.py) 用于**单机、静态来源、独立目录、随机回环端口**的端到端演练：校验来源摘要、在备份与恢复前做 SQLite `integrity_check`/`foreign_key_check`、业务行摘要与审计哈希链校验；恢复后以真实 HTTP 读取历史产品/审计/告警，再新增预报并签发、追加通知，重启服务回读并复核最终指纹。该路径已在本机和既有 CI 基线执行通过；2026-12-28 又对当前工作树重跑本机脚本并实际通过，结果见[本轮备份恢复演练](../_evidence/current-tree-rerun-20261228/README.md)。这是手动静默单机演练，不是自动定时备份、并发写入一致性、RPO/RTO 或生产灾备验收。

### 7.1 复跑步骤

脚本依赖两个 SQLite 库、通知 JSONL 与通过的 HTTP 冒烟结果；备份、恢复、源目录必须互不相同，备份/恢复目标不存在或为空。使用新的临时目录，不要覆盖 `_evidence/` 的业务归档：

```powershell
Set-Location '<仓库根目录>'
$env:PYTHONUTF8 = '1'
$py = 'python'
& $py -X utf8 scripts/smoke_day28.py --work-dir _probe\closure_source --result-json _probe\closure_source\http-e2e.json
if ($LASTEXITCODE -ne 0) { throw 'smoke_day28 failed' }

& $py -X utf8 scripts/backup_restore_drill.py `
  --source-dir _probe\closure_source `
  --backup-dir _probe\closure_backup `
  --restore-dir _probe\closure_restore `
  --result-json _probe\closure_backup_restore.json
if ($LASTEXITCODE -ne 0) { throw 'backup_restore_drill failed' }
```

看到 `BACKUP_RESTORE_DRILL_OK` 后检查结果 JSON：`pass=true`、`source_fingerprint == snapshot_fingerprint`、`final_app_audit_entries`、`after_restore`/`after_restart` 业务回读结果与最终完整性字段。脚本仅在失败路径写入 `failure` 字符串，成功结果可不含该键，不要求出现 `failure=null`；失败时保留结果与日志并定位失败阶段，不记为通过。脚本使用代码内公开演示凭据，只适用于一次性隔离环境；恢复目录含可用会话/库与通知，不应公开分发或作为匿名演示数据入库。

2026-12-28 当前工作树复跑读数：`pass=true`（成功结果未写 `failure` 键）、总耗时约 9.984 s、最终审计 18 条、审计哈希链与两库完整性通过、重启后通知 JSONL 8 行；原始结果保存在本轮 `runtime/backup-restore-result.json`。

### 7.2 正式运维要求与未覆盖

1. 维护窗先暂停新起报/调度或停服务，避免直接复制活跃 WAL 文件导致不一致。脚本使用 SQLite online backup API 复制两库，再复制通知、日志、收件等非数据库文件；它不提供多资产原子快照或写入负载下的恢复点，不能直接指向生产库。
2. 正式环境应另行实施加密备份、最小权限、异地保存、保留策略、定时调度、恢复目标（RPO/RTO）验证与失败告警；这些不在仓库脚本中。真实凭据轮换、磁盘故障、多点故障、高可用切换、容量/长稳、SLA 与自动备份告警均未演练。
3. 升级版本前备份两库与通知文件并在副本演练；数据库 schema 升级复用幂等建表/迁移。不要手工改审计链、产品、墓碑或调度游标。

## 8. 交付前验证清单

在仓库根执行以下门禁；完整命令与当前读数见[测试报告](测试报告.md)，架构与约束见 [SRS](SRS.md)。

| 检查 | 当前工作树复核口径 |
|---|---|
| 全量测试 | `python -X utf8 -m pytest`：**82 passed、43 subtests passed** |
| 覆盖率 | **84%** 语句/分支综合；3267 statements / 435 missed / 856 branches / 173 partial |
| 代码风格 | Ruff 全过 |
| 四场冻结回归 | **4/4 PASS**；不得修改参考 DC、冻结数据或放宽阈值来修绿 |
| 轻量契约 | PASS：**32 operations / 12 app_writes / 71 schemas / 264 refs**；与 `openapi.yaml` 0.2.0 一致 |
| 报告静态核验 | 总结报告 v2.2：**36 页**、目录 47 项、锚点检查通过、全部页面可抽取文本；目录项与输入摘要日期中性 |
| 文档检查 | `python -X utf8 tools/check_docs.py`：所有当前 Markdown 本地链接、代码围栏、锚点与 UTF-8 可读；历史日志/归档不计入当前文档门禁 |
| 补充运行复验（2026-12-28） | 本机双进程 HTTP 通过（7.137 s，7 条通知）；备份恢复/重启演练 `pass=true`（9.984 s，最终审计 18 条、完整性与审计链通过）；无头 Edge 既有基础流程 42/42、9 张截图；当前镜像容器 HTTP 黄金路径、真实调度/游标推进、排队初态校正与受控删除通过。记录见[本轮补充复跑](../_evidence/current-tree-rerun-20261228/README.md)。新增控件仍无真实浏览器点击证据 |

逐项建议执行：

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src'
python -X utf8 tests/regression.py
python -X utf8 -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage erase
python -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage report -m --fail-under=80
python -X utf8 -m ruff check .
python -X utf8 tools/validate_contract.py
python -X utf8 tools/check_report_v22.py
python -X utf8 tools/check_docs.py
npx --yes @redocly/cli@2.99.0 lint openapi.yaml --extends=minimal
```

回归、覆盖率与报告核验的具体脚本参数以仓库工具和测试报告为准；执行后保存本轮日志，不覆盖历史原始证据。2026-12-28 已在当前工作树完成本机进程内自动化、静态核验、真实双进程 HTTP、备份恢复、既有基础 UI 与当前镜像容器 HTTP 的补充复跑；尚未做远端托管 CI 复跑、压力/安全、生产 TLS/高可用/异地灾备或新增控件的真实浏览器验收。任何失败先定位根因再发布，不修改原始证据或伪造通过记录。

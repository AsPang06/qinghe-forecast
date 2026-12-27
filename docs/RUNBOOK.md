# 青河流域洪水预报系统（二期）运行手册

> 文档编号 QH-OPS-029　|　版本 **v2.0**　|　最终工作包 2026-12-30
>
> 适用：单机、单实例 SQLite 的演示/教学纵切（本机原生双进程，或既有的 Windows Docker Desktop 路线）。本手册说明实际实现的运行、健康、日志与重试行为，不把建议步骤写成已演练结果。最终验收口径与证据见 [`测试报告.md`](测试报告.md)、[`报告 v2.0`](../report/青河流域洪水预报系统（二期）总结报告_v2.0.pdf) 第 6–7 章及 [`_evidence/2026-12-30`](../_evidence/2026-12-30/README.md)；12/26–12/29 记录为历史快照。

## 1. 组成与状态

| 组件 | 入口/位置 | 说明 |
|---|---|---|
| App API 与工作台 | `python -m qinghe.api`，默认 `127.0.0.1:8000`；`/ui/` | FastAPI；会话、方案、预报、产品、质控告警、监控、审计；同进程内启动预报/运维后台工作线程（可配置关闭） |
| 模型服务 | `python -m qinghe.model_service`，默认 `127.0.0.1:8001` | 独立进程与独立 SQLite；内部令牌保护；App 不直接改模型库 |
| 应用库 | `QINGHE_APP_DB_PATH`，默认 `var/qinghe-app.sqlite3` | 业务状态、产品、审计、通知箱等；SQLite/WAL；受约束触发器保护关键不可变记录 |
| 模型作业库 | `QINGHE_MODEL_DB_PATH`，默认 `var/qinghe-model.sqlite3` | 模型服务作业与结果；与 App 库分离 |
| 运行日志 | `QINGHE_LOG_DIR`，未设时为 App 库同目录下 `logs/` | `access.jsonl`、`model-calls.jsonl`；JSON Lines，UTF-8 |
| 通知日志（既有） | `QINGHE_NOTIFICATION_LOG_PATH` | 产品签发/质控告警的本地投递 JSONL，与诊断日志分开 |
| 质控巡检收件目录（既有） | `QINGHE_QC_INBOX_DIR` | 后台按间隔吸收隔离来报，不污染正式输入 |

两者是两台单实例进程，不是高可用集群；`--scale`/多副本共享同一组 SQLite 不是受支持拓扑。模型队列与后台线程在进程内存中，进程退出后恢复逻辑依靠持久化状态。

## 2. 启动（原生双进程，本次实测路线）

运行依赖为 Python 3.14.8 与 `requirements.txt` 的精确直接版本；可复现安装用 `requirements.lock`。测试/覆盖率/Ruff/报告工具见 `requirements-dev.txt`，不进入运行镜像。

```powershell
# 终端 A：模型服务
Set-Location D:\新安江模型\qinghe-forecast
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<本地生成的高熵内部令牌>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 字符的本地演示口令>'
python -X utf8 -m qinghe.model_service

# 终端 B：App
Set-Location D:\新安江模型\qinghe-forecast
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<与模型服务相同的值>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 字符的本地演示口令>'
$env:QINGHE_MODEL_URL = 'http://127.0.0.1:8001'
python -X utf8 -m qinghe.api
```

- 上述口令/令牌为占位，不要提交、写日志或复用生产凭据；首次引导后持久卷已有账号，改环境口令不会自动重置旧账号。暴露到共享网络前必须换正式凭据、TLS/反向代理与账号管理；当前定位是回环本机演示。
- 原生实测用 `scripts/smoke_day28.py` 启动两个独立 uvicorn；12/30 最终证据见 [`_evidence/2026-12-30/http-e2e.json`](../_evidence/2026-12-30/http-e2e.json)（`pass=true`, `6.871 s`）。`scripts/smoke_day28.py --base-url http://127.0.0.1:8000` 可对既有服务跑黄金路径，`--key-prefix` 应在同卷重复运行时更换避免幂等键碰撞。工作台由 `node scripts/ui_smoke_day28.mjs` 驱动固定路径的无头 Edge；脚本默认落到历史 `_evidence/2026-12-28`，复跑前用 `QINGHE_EVIDENCE_DIR`、`QINGHE_UI_WORK_DIR` 指定本轮的独立输出目录，勿覆盖原始最终证据。
- Docker 路线仍以 [`compose.yaml`](../compose.yaml) 与 [`Dockerfile`](../Dockerfile) 为准（`docker compose up -d --build`）。既有历史工作包记录当时 Windows Docker Desktop/WSL2 实际构建并跑通双服务健康与 Compose HTTP 黄金路径，证据见 [`_evidence/2026-12-26`](../_evidence/2026-12-26/README.md) 与 [`2026-12-28`](../_evidence/2026-12-28/README.md)。**12/30 最终版本未重新构建/运行 Docker 最终增量，不能把旧容器证据写成最终代码在容器内的复验。** 容器中默认日志随 App 卷位于 `/data/logs/`；可用 `QINGHE_LOG_DIR` 显式指定可写路径。

## 3. 环境配置（本增量相关）

| 变量 | 默认 | 含义/约束 |
|---|---|---|
| `QINGHE_FORECAST_MAX_RETRIES` | `2` | 模型调用可重试失败后的额外重试次数，非负整数；总尝试次数 = 1 + 该值，默认最多 3 次 |
| `QINGHE_FORECAST_RETRY_BACKOFF_SECONDS` | `0.25` | 基础退避秒数，必须 > 0；第 n 次失败后等待 `基础 × 2^(n−1)`（默认 0.25 s、0.5 s），期间响应停机取消 |
| `QINGHE_LOG_DIR` | 未设（App 库父目录的 `logs/`） | 访问/模型调用 JSONL 目录，必须为服务进程可写；不是通知箱/通知日志的替代 |
| `QINGHE_MODEL_URL` | `http://127.0.0.1:8001` | App 调模型服务地址 |
| `QINGHE_FORECAST_WORKER_ENABLED` / `QINGHE_OPERATIONS_WORKER_ENABLED` | 启用 | 显式 `0/false/off/no` 关闭相应后台线程；禁用时需另行处理作业，不是推荐生产模式 |
| `QINGHE_QC_INBOX_DIR` / `QINGHE_NOTIFICATION_LOG_PATH` / `QINGHE_NOTIFICATION_WEBHOOK_URL` | 既有默认 | 既有运维/通知配置，语义不变 |

配置由 [`src/qinghe/settings.py`](../src/qinghe/settings.py) 解析；非法整数/非正数退避在启动配置构造时失败，不静默夹到合法值。修改环境配置需重启进程；没有无重启热加载。

## 4. 健康、指标与日志排查

### 4.1 `/health`

无需业务会话即可探活，返回总体状态和分项：

- `checks.database`、`checks.param_registry`、`checks.model_service`、`checks.notification_delivery`：保持既有依赖/通知健康检查；通知有待重试/失败时反映真实状态。模型服务不可达应视为依赖异常，不是伪造健康。
- `runtime`：`pid`、`uptime_seconds`、`active_threads`、`app_db_bytes`、`disk_free_bytes`。这是**当前进程的即时快照**，不是跨实例监控。
- `http_requests`：`total_requests`、`status_classes`、`avg_duration_ms`、`p95_duration_ms`、`max_duration_ms`。基于该进程启动后观察到的请求（保留最近 500 个耗时样本），重启清零；p95 是小样本诊断值，不是容量 SLA 或持久 APM 时序。监控请求本身也经中间件计量。
- 任一检查非 `ok` 时总体为 `degraded`（HTTP 状态由既有接口返回）；不要仅看进程活着，应同时看模型依赖、结果校验与通知失败数。

日志排查步骤：先 `GET /health` 看依赖与最近请求延迟；再在日志目录按请求 `request_id`（响应头 `X-Request-ID`）关联 `access.jsonl` 与含先前缀的模型调用记录；按 `forecast_id` 查 `model-calls.jsonl` 的 `attempt/model_request_id/outcome/error_code/retryable/will_retry` 与 App 审计/任务详情。`curl.exe -fsS http://127.0.0.1:8000/health` 可做基本探活。

### 4.2 JSONL 日志

- **访问日志** `access.jsonl`：每个请求一条 JSON，字段包括 `ts`（UTC ISO）、`level`、`logger`（`qinghe.access`）、`event`（`http_request`）、`request_id`（`req_…`）、`method`、`path`、`status`、`duration_ms`。只记录方法、路由路径、状态、耗时与关联 ID，不记录请求体、响应体、查询串、Authorization/Cookie、密码或令牌；登录凭据不会因开启访问日志而落盘。业务异常处理仍沿用既有脱敏错误信封。
- **模型调用日志** `model-calls.jsonl`：logger `qinghe.model_call`，`event=model_call`，关联 `forecast_id`、`attempt`、`model_request_id`、`outcome`（成功/失败）、`duration_ms`、`error_code`、`retryable`、`will_retry` 等字段；排查时先用 `request_id`/`forecast_id` 缩小范围。
- 文件为追加、每行完整 JSON；由进程内锁串行化每次写入。**没有内置日志轮转/压缩/保留策略**，生产化前应由运维配置外部轮转并保留现场；不能依靠删除日志改变数据库审计/产品记录（后两者独立且不可被业务 API 改写）。
- 日志写失败不能让业务响应崩溃；若目录不可写，先修权限/路径。测试 `/health` 请求日志的关联与脱敏见 [`tests/test_day29.py`](../tests/test_day29.py) 与 [`logs/access.jsonl`](../_evidence/2026-12-30/logs/access.jsonl)。

## 5. 预报失败与重试（实际语义）

1. 正常起报先持久化任务/快照，后台 worker 调用模型服务；任务有状态、尝试次数、失败码/消息/可否重试与耗时，审计记录关键动作。
2. 第 1 次尝试沿用既有模型请求幂等键 `qhm-{forecast_id}`；后续尝试用 `qhm-{forecast_id}-r{attempt}`，避免把新尝试误当作模型服务已受理的同一幂等请求。
3. 仅当异常是 `ForecastFailure` 且 `retryable=True`、还有剩余预算且 worker 未停止时重试：例如模型服务不可达/请求超时、模型服务暂时无法返回作业状态、合法性无法判定的受理响应、模型作业超时等。校验失败、请求被拒、未配置外部令牌、快照不可用、结果结构非法、业务数据不一致等为不可重试，直接失败。
4. 每次重试前由 `forecasting.record_forecast_attempt` 持久推进 `attempt_count`，只允许从较小值前进到本次尝试号；若状态已不是运行中或计数不符合预期，以不可重试 `FORECAST_EXECUTION_FAILED` 结束，避免覆盖终态/并发结果。尝试次数可在任务详情/模型调用日志与失败记录中核对；它不等于成功次数或模型服务内部计数。
5. 重试耗尽或不可重试错误均将任务明确标记为失败并留下脱敏失败信息；失败任务不会生成可签发产品，也不会被重试悄悄改回成功。人工恢复：核对方案/输入/模型服务健康后，可重新起报，或对已保存的源预报发起回放形成新草稿；人工重试使用新 `forecast_id`，不是原地复活旧失败任务，也不绕过值班长签发。
6. 模型服务不可达/长期宕机超过预算时任务最终失败是预期行为；先修复依赖再人工起报。worker 优雅停机（`_stop` 被置位）时不安排下一次重试。重试预算对有界瞬态故障有效，不是无限重试或高可用承诺。

## 6. 日常巡检与角色协作

- **预报员：** 查看数据/方案、提交/回放预报、查看结果/导出；不能签发或确认告警。失败后先看任务详情失败码与日志，不重复点击期待绕过预算（幂等键保护同载荷至多一个任务）。
- **值班长：** 复核成功草稿、退回或签发/更正；失败任务无签发入口，退回终态须重新起报。签发/更正形成不可变产品与审计，不修改原产品。
- **巡检员：** 查看告警/日常监控/健康并确认告警；`GET /api/v1/monitoring/daily?date=YYYY-MM-DD`（Asia/Shanghai 业务日，仅 inspector/admin）统计任务数/成功率/耗时、7 日滚动 DC、缺测、到达率、通知待投递健康等。无合格观察分母时到达率为 `null`、界面 `—`，不伪造 0/100%。健康快照用于排障，不代替日监控业务统计。
- **系统管理员：** 方案登记/激活/停用/回滚、监控/审计；不签发、不确认告警、不改已签发产品。审计按角色可查；审计/产品由数据库约束与触发器保护，但 SQLite 文件属主仍可能绕过，不是外部公证。
- 通知与质控巡检沿用 12/28 行为与各自配置；真实交付实测为本机日志/回环验收，真实第三方 webhook、短信/政务网关未联调。

## 7. 备份、恢复与重启（建议流程，未做演练）

> 状态声明：仓库有 SQLite 持久化与单机重启恢复逻辑，但 **未执行端到端备份恢复演练**，以下只是上线前应演练的运维建议，不是已通过验收的结论。

1. 选定维护窗，暂停新起报/巡检或停 App/模型服务，避免只复制一个 WAL 主库造成不一致快照。
2. 对 App 库、模型库、`logs/`、通知日志/箱、配置与质控收件目录分别做带时间戳副本；在停机窗口用 SQLite 在线备份 API（如 Python `sqlite3.Connection.backup`）或 `VACUUM INTO` 生成一致性快照比直接拷贝活跃 WAL 文件更稳妥；保留原件的哈希/权限。
3. 恢复到隔离目录/新环境，先校验所需文件/目录可读可写并确认凭据来自安全注入；按第 2 节启动。核对 `/health`、参数/黄金指纹、历史任务/产品/审计读取、通知待投递处理与一次新预报，再决定是否替换原环境。
4. 重启后恢复逻辑会处理中断的前台任务等既有恢复；不能把“进程起来了”单独当作数据无损证明。恢复演练记录应含实际命令、耗时、指纹对照与失败/回滚步骤；当前报告第 7 章将此项列为未验收。

## 8. 发版前验证清单

在 `qinghe-forecast` 根按 [`测试报告.md`](测试报告.md) 第 3 节执行 pytest、分支覆盖率、Ruff、四场冻结回归、轻量契约、真实 HTTP/UI 冒烟与报告核验；12/30 最终本地结果参考 **pytest 73 passed / 35 subtests、分支覆盖率 83%、Ruff 全过、回归 4/4 PASS、契约 PASS、HTTP 6.871 s、UI 42/42（9 张截图）、报告 53 页 / 目录 47 项 / 68 个锚点 / 53 页可抽取文本**，原始读数见 [`_evidence/2026-12-30`](../_evidence/2026-12-30/README.md)。任何失败先定位再发布，不修改原始证据日志；数据/参数变更必须走版本治理与重算指纹，不能通过放宽 DC 门限或篡改冻结参考值“修绿”。Docker/远端 CI 若作为发布门禁，须在本机实际重跑并留存证据后再声明通过；最终报告和发布标签不会把未重跑项算作通过。

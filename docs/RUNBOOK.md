# 青河流域洪水预报系统（二期）运行手册

> 文档编号 QH-OPS-029　|　版本 **v2.0**　|　所属阶段：最终交付阶段
>
> 适用：单机、单实例 SQLite 的演示/教学纵切（本机原生双进程，或既有的 Windows Docker Desktop 路线）。本手册说明实际实现的运行、健康、日志与重试行为，不把建议步骤写成已演练结果。v2.0 最终验收口径与证据见 [`测试报告.md`](测试报告.md)、旧报告 v2.0 第 6–7 章及 [`_evidence/final-delivery`](../_evidence/final-delivery/README.md)；旧报告及旧版工具已退出当前树，归档在 Git 历史提交 `f1b5b23`。服务化与容器阶段–质量收口阶段记录为历史快照。交付后另做的最终增量容器与备份恢复实测见[闭环补强证据](../_evidence/post-delivery-hardening/README.md)，不改写 v2.0 冻结件及其当时边界；随后隔离恢复演练已纳入 CI，GitHub 托管 runner 也实测在线干净构建与最终容器 HTTP（[run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695)），详见[远端 CI 归档](../_evidence/post-delivery-hardening/remote-ci/README.md)。带入 v0.2.0 增量的 [run 52124737887](https://github.com/AsPang06/qinghe-forecast/actions/runs/52124737887) 两作业亦成功，见[v0.2.0 增量与复验记录](../_evidence/scheduled-forecast-increment/README.md)。
>
> **当前同步报告补记：** 现行交付说明见 [`总结报告 v2.2`](../report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)及其[核验日志](../report/build/v22-report-check.log)。它已按课程第四讲必做 M1–M5 与选做 O1–O4 重排完成情况，并在第 9 节自动调度、初态校正之外补入第 10 节方案受控删除。新增删除、调度、校正控件仅通过后端自动化与静态脚本验证，尚未新增真实浏览器 E2E。下文保留 v2.0/增量的历史版本号与原始读数，不追改当时结论；当前能力、限制与验证口径以 v2.2 报告、测试报告第 10 节及本节为准。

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
Set-Location '<仓库根目录>'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<本地生成的高熵内部令牌>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 字符的本地演示口令>'
python -X utf8 -m qinghe.model_service

# 终端 B：App
Set-Location '<仓库根目录>'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<与模型服务相同的值>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 字符的本地演示口令>'
$env:QINGHE_MODEL_URL = 'http://127.0.0.1:8001'
python -X utf8 -m qinghe.api
```

- 上述口令/令牌为占位，不要提交、写日志或复用生产凭据；首次引导后持久卷已有账号，改环境口令不会自动重置旧账号。暴露到共享网络前必须换正式凭据、TLS/反向代理与账号管理；当前定位是回环本机演示。
- 原生实测用 `scripts/smoke_day28.py` 启动两个独立 uvicorn；最终交付阶段证据见 [`_evidence/final-delivery/http-e2e.json`](../_evidence/final-delivery/http-e2e.json)（`pass=true`, `6.871 s`）。`scripts/smoke_day28.py --base-url http://127.0.0.1:8000` 可对既有服务跑黄金路径，`--key-prefix` 应在同卷重复运行时更换避免幂等键碰撞。工作台由 `node scripts/ui_smoke_day28.mjs` 驱动固定路径的无头 Edge；脚本默认落到历史 `_evidence/business-control-and-issuance`，复跑前用 `QINGHE_EVIDENCE_DIR`、`QINGHE_UI_WORK_DIR` 指定本轮的独立输出目录，勿覆盖原始最终证据。
- Docker 路线仍以 [`compose.yaml`](../compose.yaml) 与 [`Dockerfile`](../Dockerfile) 为准（`docker compose up -d --build`）。既有历史工作包记录当时 Windows Docker Desktop/WSL2 实际构建并跑通双服务健康与 Compose HTTP 黄金路径，证据见 [`_evidence/model-service-containerization`](../_evidence/model-service-containerization/README.md) 与 [`业务闭环阶段证据`](../_evidence/business-control-and-issuance/README.md)。v2.0 最终验收本身没有重跑镜像。**交付后补强**已用最终上下文按仓库 Dockerfile 做本地旧镜像**离线增量构建**，独立项目 `qinghe-final-check` 两服务 `healthy`，回环 HTTP E2E `pass=true`（4.004 s）；容器内 26 个代码/前端/配置文件的 SHA-256 与最终宿主树一致。原 Dockerfile 的联网全新构建在本机失败（拉取元数据被拒绝），失败原始日志与成功证据同见[闭环补强记录](../_evidence/post-delivery-hardening/README.md)。因此本机最终增量容器有实际运行证据，但本机 Windows 干净环境联网全新构建仍未通过。随后同一部署定义在 GitHub 托管 Linux runner 上以 `--no-cache` 在线干净构建通过，两个服务 `healthy` 且回环 HTTP E2E `pass=true`（5.884 s，[run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695)）；这是另一个环境的实测，不改写本机失败，详见[远端 CI 归档](../_evidence/post-delivery-hardening/remote-ci/README.md)。容器中默认日志随 App 卷位于 `/data/logs/`；可用 `QINGHE_LOG_DIR` 显式指定可写路径。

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
- 日志写失败不能让业务响应崩溃；若目录不可写，先修权限/路径。测试 `/health` 请求日志的关联与脱敏见 [`tests/test_day29.py`](../tests/test_day29.py) 与 [`logs/access.jsonl`](../_evidence/final-delivery/logs/access.jsonl)。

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
- 通知与质控巡检沿用业务闭环阶段行为与各自配置；真实交付实测为本机日志/回环验收，真实第三方 webhook、短信/政务网关未联调。

## 7. 备份、恢复与重启（已演练的单机脚本）

> 状态：交付后新增的 [`scripts/backup_restore_drill.py`](../scripts/backup_restore_drill.py) 已在本机完成**单机、静态来源快照、独立目录、随机回环端口的端到端演练**。正式轮次 `pass=true`，总耗时 11.457 s，历史产品指纹、审计与告警可读，新增预报/签发/通知在重启后仍在。原始读数和成功/失败日志见[闭环补强记录第 3 节](../_evidence/post-delivery-hardening/README.md#3-备份恢复与重启的正式轮次)。该脚本随后已纳入 CI `verify`，[run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695) 实际执行通过（`pass=true`、6.982 s、审计 15→18、通知 8 行，见[远端 CI 归档](../_evidence/post-delivery-hardening/remote-ci/README.md)）。这只证明该脚本与路径可恢复并继续业务，不是自动定时备份、生产灾备、异地多副本、RPO/RTO 或高可用验收；CI 按提交触发，亦非生产备份调度。脚本面向演练时的静默来源，不声称在并发写入下跨 SQLite 与通知文件提供原子快照。

### 7.1 可复跑步骤（本机演示凭据）

1. 先用独立工作目录和结果文件生成一份停止后的 HTTP 演示快照。`smoke_day28.py` 自行启动并停止两个隔离 uvicorn，留下 App/模型库、通知日志及冒烟结果；不要用正在承载其他数据的生产卷。下列脚本默认使用代码内的公开演示口令，仅适用于本机一次性隔离环境：

   ```powershell
   Set-Location '<仓库根目录>'
   $env:PYTHONUTF8 = '1'
   $py = 'python'
   & $py -X utf8 scripts/smoke_day28.py --work-dir _probe\closure_source --result-json _probe\closure_source\http-e2e.json
   if ($LASTEXITCODE -ne 0) { throw 'smoke_day28 failed' }
   ```

2. 让备份、恢复和源目录互不相同，且备份/恢复目标不存在或为空；脚本缺任一 `app.sqlite3`、`model.sqlite3`、`notifications.jsonl`、`http-e2e.json` 或 `pass!=true` 都会拒绝。使用新目标保存原件，不要覆盖证据目录已有正式结果：

   ```powershell
   & $py -X utf8 scripts/backup_restore_drill.py `
     --source-dir _probe\closure_source `
     --backup-dir _probe\closure_backup `
     --restore-dir _probe\closure_restore `
     --result-json _probe\closure_backup_restore.json
   if ($LASTEXITCODE -ne 0) { throw 'backup_restore_drill failed' }
   ```

3. 看到 `BACKUP_RESTORE_DRILL_OK` 后检查结果 JSON 的 `pass=true`、`failure=null`、`source_fingerprint == snapshot_fingerprint`、`final_app_audit_entries`、`after_restore/business_after_restore/after_restart` 与最终完整性字段。脚本在备份/恢复前做 `PRAGMA integrity_check`、`foreign_key_check`、业务行摘要和审计哈希链核验；恢复环境依次只读历史，通过真实 HTTP 新增一次预报并签发产品，等待本地通知落盘，再终止服务并重启回读、复核最终指纹。出现失败应保留日志与失败阶段，不把它记为通过。

### 7.2 运维建议与本次未覆盖

1. 生产维护窗仍应先暂停新起报/巡检或停 App/模型服务，避免只直接复制一个活跃 WAL 主库造成不一致快照；演练脚本用 SQLite online backup API 复制两库，再复制日志、通知、收件与配置等非数据库资产，并在冷/静默快照上比较整包摘要。它没有实现跨多个资产的同步事务，也没有在写入负载下测试恢复点。
2. 正式环境应对备份加密、限制权限、异地保存并设置保留策略，按业务需要另做定时调度与恢复目标验证；这些不在该脚本中。恢复目录包含可继续使用的演示会话/库与通知，仅用于本机验证，不随仓库提交，也不可当作匿名演示数据公开分发。
3. 该入口面向本机隔离演练和静态演示数据，不应直接指向生产库或生产环境运行。本次未演练真实凭据轮换、生产磁盘故障、多点故障、高可用切换、容量/耗时 SLA 或自动备份失败告警。

## 8. 发版前验证清单

在 `qinghe-forecast` 根按 [`测试报告.md`](测试报告.md) 第 3 节执行 pytest、分支覆盖率、Ruff、四场冻结回归、轻量契约、文档检查、真实 HTTP/UI 冒烟与报告核验；v2.0 最终本地结果参考 **pytest 73 passed / 35 subtests、分支覆盖率 83%、Ruff 全过、回归 4/4 PASS、契约 PASS、HTTP 6.871 s、UI 42/42（9 张截图）、报告 53 页 / 目录 47 项 / 68 个锚点 / 53 页可抽取文本**，原始读数见 [`_evidence/final-delivery`](../_evidence/final-delivery/README.md)。交付后补强的结果另见[闭环补强记录](../_evidence/post-delivery-hardening/README.md)及其[远端 CI 归档](../_evidence/post-delivery-hardening/remote-ci/README.md)：本机完成容器离线增量 + 回环 E2E、备份恢复/重启演练，此前的[远端质量门禁 run 52115917202](https://github.com/AsPang06/qinghe-forecast/actions/runs/52115917202) 全部步骤通过；后续 [run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695)（提交 `0b7340d…`）两作业全成功：`verify` 质量闸门及隔离恢复演练通过（6.982 s），独立容器作业在全新 GitHub 托管 Linux runner 在线联网构建通过、双服务 `healthy`、真实回环 HTTP E2E `pass=true`（5.884 s）。带入 v0.2.0 增量的 [run 52124737887](https://github.com/AsPang06/qinghe-forecast/actions/runs/52124737887) 两作业亦成功；托管 runner 的成功不消除本机 Windows 联网失败记录，也不是生产灾备、自动定时备份或容量验收。任何失败先定位再发布，不修改原始证据日志；数据/参数变更必须走版本治理与重算指纹，不能通过放宽 DC 门限或篡改冻结参考值“修绿”。最终报告和发布标签不会把未重跑项算作通过，补强结果单独记账。

## 9. v0.2.0 功能增量：自动调度与排队期初态校正

> 第 1–8 节及 v2.0 冻结标签/证据继续有效。本节是 v0.2.0 功能增量的运行说明；未新增生产部署、真实外部调度器、第三方通知、容量或高可用保证。新增本地自动化读数和限制见[测试报告第 9 节](测试报告.md#9-交付后-v020-功能增量验证与规范化复验不改写-v20-与前节冻结读数)与[v0.2.0 增量与复验记录](../_evidence/scheduled-forecast-increment/README.md)。

### 9.1 启动依赖与配置

1. 先按第 1、2 节启动模型服务与应用；自动调度线程默认随应用启用，但它**只负责创建 queued 任务**，实际执行仍需预报 worker 与模型服务可用。只启动调度线程而停用预报 worker，会按设计保留排队任务；值班长此时可校正排队期初态。
2. 本次新增配置均为环境变量，重启应用后生效（未改 `.env` 模板或生产编排）：
   - `QINGHE_SCHEDULE_WORKER_ENABLED`：默认启用；设为 `0`、`false`、`off` 或 `no` 可停止调度线程，不影响已创建任务的人工处理。
   - `QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS`：默认 `5.0`，必须为正有限数；巡检更频繁会增大 SQLite 轮询频率，本次未做生产容量调优。
   - `QINGHE_FORECAST_WORKER_ENABLED` 与 `QINGHE_FORECAST_POLL_INTERVAL_SECONDS`：沿用既定预报 worker 配置，调度任务仍由它执行。
3. 新版本启动时按既有 schema 初始化流程在原应用库创建调度/校正相关表列；**升级前仍按第 7 节给双库做可恢复备份**，并在副本上演练。不要手工改审计链或调度游标来“修复”状态。

### 9.2 管理员登记并观察自动调度

1. 管理员在工作台「方案登记」选择 `daily` 或 `flood_season`（`manual` 不允许携带调度配置），设置 `Asia/Shanghai` 本地时刻、来源场次、提前时段数 `lead_periods=1..n_periods`；汛期须满足同年 `flood_start < flood_end` 的 `MM-DD`。保存后按既有方案生命周期启用（实际业务操作仍遵循既定角色与治理规则）；只有 `active` 方案会被调度器选中。
2. 任意已认证角色在工作台方案列表点击「查看调度游标」（或 `GET /api/v1/schemes/{scheme_id}/schedule` 读取）查看 `next_due_at`、`next_offset`、状态和 `terminal_reason`。到期后创建的业务预报来源字段含 `schedule_id`、`scheduled_for`、`input_offset`，并在 `schedule_runs` 留槽位记录。服务有多个自动任务时勿以单个任务完成推断整条调度链已全部成功。
3. 滚动语义：前序 queued/running 时等待；前序成功才使用其 `state_end` 与输入片段推进下一段；前序失败（重试耗尽终态）将调度状态置 `blocked`、终止原因 `PREDECESSOR_FAILED`，不会跳过失败段；输入用完置 `exhausted`、`INPUT_EXHAUSTED`。当前没有公共 API 重置终止的调度游标或“强制起报”按钮，出现 blocked/exhausted 应保留数据库、日志与任务结果并按故障流程报告，由维护者评估新建方案/人工任务，不要直接篡改游标。

### 9.3 值班长校正排队期初态

1. 仅 `chief` 且预报 `task_status=queued`（尚未被模型认领）时可操作；在工作台预报详情「初始状态」区点击「校正初始状态」，填写七个状态量 `WU/WL/WD/S/QS/QI/QG` 的完整新值（均须非负有限数）和至少 2 个字符的原因。也可调用 `POST /api/v1/forecasts/{forecast_id}/initial-state`，请求体为 `{"state0":{...七个键...},"reason":"..."}`，并带幂等键；契约见 [OpenAPI](../openapi.yaml)。
2. 成功时生成新不可变快照、更新 queued 任务的快照引用，旧快照保留；详情/响应可查版本、前值/后值、操作者、原因、新快照与 `FORECAST_INITIAL_STATE_ADJUSTED` 审计。重复同键同载荷不重复生效，同键异载荷判冲突；任务已 running/终态、越权或参数错误应保留原响应，按既有错误码处理。
3. 校正不会重置或重启任务，也不会阻止 worker 随后的原子认领。窗口很短时请先按第 9.1 节暂停 worker 或在维护窗操作，避免与认领竞争；若已 running，系统拒绝修改，应走既定的失败重提/重放而非改运行中任务。

### 9.4 本增量验证与未覆盖

- 本地自动化通过：规范化修改后复验的全量测试 **79 passed、43 subtests**（62.35 s）；分支覆盖率 **84%**（3225 statements）；Ruff 全过；轻量契约 PASS（含健康检查版本常量与示例一致性）；冻结回归 **4/4 PASS**；报告静态核验通过（53 页、68 个锚点、53/53 页可抽取文本）；`tools/check_docs.py` 输出 `DOCS_CHECK_OK markdown=23 local_links=354 anchors=11 portable_current_docs=PASS`；内联脚本仅 `node --check` 语法通过。命令与限制见[测试报告第 9 节](测试报告.md#9-交付后-v020-功能增量验证与规范化复验不改写-v20-与前节冻结读数)。
- 初版本地验收未重跑真实双进程 HTTP E2E、Docker/Compose、GitHub Actions、无头 Edge UI、压力/安全或 Word/PDF 报告；原增量提交 `ee757b9` 随后已由远端 CI 两作业通过（其中容器作业走既有真实 HTTP 黄金路径），但不执行新增调度/校正 UI 的浏览器点击，也不重新生成报告。不要把 v2.0 旧通过数视为新增 UI 已验证。调度测试用构造时刻与临时单机 SQLite；时区固定 `Asia/Shanghai`，未验证夏令时（上海无夏令时但其他时区不在范围）、分布式时钟、多个 worker 实例、高可用或生产 SLA。

## 10. v2.2 方案受控删除与当前验证口径

本节对应课程第四讲 M4 的受控删除补强；前 9 节的历史读数保留，当前验证以[测试报告第 10 节](测试报告.md)为准。

### 10.1 管理员删除未使用的方案

1. 先确认目标是误登记且尚未投入使用的 `draft` 方案，或已经停用且从未产生预报/调度结果的 `inactive` 方案。`active` 方案须先按第 9 节与既有方案治理流程停用；已有预报或 `schedule_runs` 槽位的方案必须保留，系统会以 `409 STATE_CONFLICT` 拒绝删除并返回引用计数。删除前仍建议按第 7 节备份双库。
2. 工作台管理员方案列表对该类方案显示「删除未使用方案」，点击后填写原因确认；或直接调用 `DELETE /api/v1/schemes/{scheme_id}`，仅 `admin` 令牌，请求头带 `Idempotency-Key`，JSON 请求体为 `{"reason":"至少两个字符的删除原因"}`。`manual` 或自动调度方案的删除条件都以是否产生预报/调度槽位为准；仅登记过调度定义但尚无槽位/预报不等于已使用，实施前应先核对列表与详情。
3. 成功返回 `action=SCHEME_DELETED`、`scheme` 快照与 `audit_id`。系统在同一 SQLite 事务写 `scheme_deletions` 墓碑与追加式审计，不物理删除方案、修订或既有审计；普通列表、详情、调度视图、新预报方案选择与再次删除都会隐藏/视为不存在（404）。若后续需要新方案，请重新登记新 ID，不要尝试改墓碑、解除隐藏或手工改库。
4. 同键同载荷的网络重试返回首次成功响应，不追加第二份墓碑/审计；同键异载荷返回 `409 IDEMPOTENCY_KEY_REUSED`。删除后无法通过普通业务 API 恢复，只能从备份恢复整个库或按受控变更流程处理；保留历史不等于可逆删除。`SCHEME_DELETED` 可在管理员审计视图/`GET /api/v1/audit-logs` 中按权限检索。

### 10.2 当前验证、兼容与边界

- 当前工作树本机复跑：pytest **82 passed、43 subtests passed**；语句/分支综合覆盖率 **84%**（3267 statements / 435 missed / 856 branches / 173 partial）；Ruff PASS；四场冻结回归 **4/4 PASS**；轻量契约 **PASS**（32 operations / 12 app_writes / 71 schemas / 264 refs）；文档检查与 v2.2 报告核验通过。原始日志与读数见[测试报告第 10 节](测试报告.md)及 [v2.2 报告](../report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)。
- 数据库升级复用既有 `connect` 的幂等建表/迁移，新增 `scheme_deletions` 表及防更新/删除触发器；旧库的既有方案/修订/预报数据不迁移删除。升级前仍按第 7 节备份，并在副本验证后启动；不要手工复制或省略约束。新增表/触发器计数为当前 23 表、23 触发器物理模式的一部分。
- 删除工作台入口仅经 `node --check` 类静态语法验证，**没有**新增真实浏览器点击、截图、响应式或可访问性 E2E；后端权限/状态/幂等/审计由进程内 TestClient 验证。v2.2 本轮没有重跑真实双进程 HTTP、无头 Edge、Compose、备份恢复、容量/安全或远端 CI；既有归档结论只覆盖其基线，不能外推到新按钮或生产。选做 O1 实时校正、O2 超警自动判别并通知、O3 集合预报未实现，O4 基础工作台已交付。

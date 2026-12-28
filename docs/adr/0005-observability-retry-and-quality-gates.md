# ADR-0005：可观测性、预报有界重试、水量平衡修复与质量门禁

- 状态：已实现并在本机原生双进程验收；容器与远端 CI 未在本次复验
- 阶段：质量收口阶段
- 关联：[`src/qinghe/observability.py`](../../src/qinghe/observability.py)、[`src/qinghe/forecast_worker.py`](../../src/qinghe/forecast_worker.py)、[`src/qinghe/forecasting.py`](../../src/qinghe/forecasting.py)、[`src/xaj/model.py`](../../src/xaj/model.py)、[`tests/test_day29.py`](../../tests/test_day29.py)、[`tests/test_water_balance.py`](../../tests/test_water_balance.py)、[`docs/测试报告.md`](../测试报告.md)、[`docs/RUNBOOK.md`](../RUNBOOK.md)

## 背景

业务闭环阶段的纵切已有健康依赖、日常业务监控、持久化任务状态、产品签发/回退/更正、通知重试与审计，但运行诊断仍只能看到零散依赖状态；没有逐请求关联、模型调用尝试记录、进程资源/HTTP 快照。预报 worker 对模型服务的瞬态超时或不可达一次失败就把任务置为失败，缺少自动有界恢复的路径；失败次数也无法从数据库核对。另一方面，水量平衡审计发现在有 `IM` 的时段，`RIM = PE_pos × IM` 已计入总产流，却仍在蓄水更新中被保留为土壤/张力水，导致逐时段凭空增水。项目还缺一套可重复的本地与 CI 质量门禁，以及把质量收口阶段实际结果写入最终报告的交付机制。

## 决策

### 1. 先修物理状态更新，再重算资产指纹

- 保持产流/汇流与参数不变，蓄水式改为 `W' = W0 + PE − (R − W_over) − RIM`：不透水面积产流直接进河网，不得同时留存在张力水中。修复后用收支闭合、极端输入与 `IM > 0` 构造场景测试，而不是用放宽回归门限掩盖缺陷。
- 引擎源码改变必须更新 `data/golden/baseline.json` 与 `manifest.json` 的源码 SHA-256，但**冻结 CSV、16 个参数、事件角色与参考指标数值不改**。回归仍比较当前 DC 与冻结参考 DC，差在浮点量级；高 DC 只作为合成数据复现证据。

### 2. 轻量、无新增外部依赖的可观测性

- 采用 Python 标准库 `logging` 与自建 JSON Lines 格式化/文件处理：访问日志 `access.jsonl` 与模型调用日志 `model-calls.jsonl`，不为此引入 Prometheus/OpenTelemetry 服务依赖。日志目录由 `QINGHE_LOG_DIR` 指定，未设时放 App 库同目录 `logs/`；每行自带 UTC 时间、logger、event 与上下文字段。
- API 中间件为每请求生成 `request_id`（`req_…`），在响应头 `X-Request-ID` 返回并在访问日志记录方法、路径、状态、耗时；**不记录**查询串、请求/响应体、认证头、Cookie、密码或令牌。日志记录失败不能破坏业务响应。模型调用以 `forecast_id`、`attempt`、`model_request_id`、结果、耗时、错误码、可重试与是否将重试关联同一条排障链。
- `/health` 保留数据库/参数/模型/通知分项，并增加进程内 `runtime`（pid、uptime、线程数、App 库字节数、磁盘可用）与 `http_requests`（总数、状态类、均值、p95、最大耗时，最近 500 个样本）。任一检查非 ok 时总体 degraded；它是本进程快照，重启清零，不承诺跨实例聚合或长期指标保留。业务日统计仍由 `GET /api/v1/monitoring/daily` 从持久化数据计算，角色与口径不变。

### 3. 模型调用失败采用有界、可审计、非幂等污染的自动重试

- `QINGHE_FORECAST_MAX_RETRIES` 默认 2（总尝试最多 3），`QINGHE_FORECAST_RETRY_BACKOFF_SECONDS` 默认 0.25 s，第 n 次失败后指数退避 `基础 × 2^(n−1)`；仅在异常标记 `retryable=True`、有剩余预算且 worker 未停止时重试。校验/被拒/快照不可用/结果非法/持久状态不符合预期等不可重试错误立即失败；最终失败仍保留失败状态与脱敏错误，不产生产品。
- 每次尝试使用可区分的模型请求幂等键：首次 `qhm-{forecast_id}`，后续 `qhm-{forecast_id}-r{attempt}`，避免复用已有作业键造成“假成功/旧结果”。数据库 `attempt_count` 通过 `record_forecast_attempt` 在进入下一次尝试时只允许按较小值向当前尝试号推进，状态不是运行中则拒绝，防止覆盖终态或并发执行。
- 重试耗尽后人工恢复必须重新起报或回放形成新草稿（新 `forecast_id`），不自动复活终态、不绕过签发。重试逻辑是对瞬态模型调用故障的有界缓解，不是对长期宕机、数据错误或所有异常的吞错，也不改变单机 SQLite 无高可用的边界。

### 4. 把本地实测门禁固化并可复现

- 正式测试从 unittest 迁到/并存 pytest：全量 73 项，包含 9 项水量专项、5 项 day29 集成与既有业务/引擎/校验/部署资产测试；分支覆盖率用 `coverage run --branch --source=src`，本轮总覆盖 83%，是实测基线而非 100% 目标或每个异常分支都已集成验证的声明。Ruff 仅启用经典错误/未定义名规则 `E4,E7,E9,F`，对冻结内核/历史写法保留最小 per-file ignore，不做大规模风格重排。
- `.github/workflows/ci.yml` 在 Python 3.14 环境装 `requirements-dev.txt` 后顺序执行冻结回归、pytest、分支覆盖率（报告并设 80% 下限，本轮实测 83%）、Ruff、轻量 OpenAPI 校验、报告目录/锚点核验与既有 Redocly lint；工作流配置只是可复现意图，本次未实际触发远端 Actions，不声称远端 CI 通过。测试/覆盖率/回归/契约/HTTP/UI/报告核验的原始日志保存在 `_evidence/quality-hardening/`，数值以日志和 JSON 为准。
- 报告工具以 python-docx 生成 DOCX、LibreOffice 无头转 PDF、pypdf 抽取文本验证。`check_report.py` 核对目录标题的印刷页码与实际 PDF 页、关键文本锚点与逐页可提取文本；最终报告 v1.0 为 49 页、41/41 目录项、62 锚点、49/49 页可提取。第 6–7 章写明实现、测试、实际界面截图、未完成项与适用边界。

## 备选方案与取舍

- **接入 Prometheus/OpenTelemetry、集中日志**：对目标部署更专业，但引入新基础设施与依赖，超出单机教学纵切；先用无依赖 JSONL + 健康快照满足排障与验收，后续可平滑转接采集器。
- **只记录应用日志到 stdout/直接重试无限次**：stdout 难以按请求关联与长期查证；无限重试会掩盖持续故障、拖住 worker 并可能越过任务超时。选择有预算、只对可重试错误、持久计数并保留终态失败。
- **失败任务原地重跑/复用原 forecast_id**：简单但可能破坏状态机/幂等键语义与审计可追溯性；复用人工作业创建或回放的新预报，保留原失败记录。
- **直接改参考 DC 或冻结数据让回归通过**：会损害质量证据与可复现性；本次只修状态式、重算源码指纹，参考指标与数据集不动。

## 事实与局限

- 本次最终门禁：pytest `73 passed, 35 subtests passed in 34.72s`；覆盖率 83%（2,893 statements/406 miss，732 branches/155 partial）；Ruff `All checks passed!`；四场冻结回归 4/4 PASS、DC 差约 1e-5 或更小；原生双 uvicorn HTTP 黄金路径 pass=true（8.579 s）；无头 Edge UI 42/42（约 20.4 s、9 截图）。原始输出见 [`_evidence/quality-hardening/README.md`](../../_evidence/quality-hardening/README.md)。
- 日志无内建轮转/压缩与权限管理；JSONL 写失败只保证不拖垮业务，目录不可写需运维处理。健康指标为进程内最近样本，重启清零、不是监控系统或容量 SLA。
- 自动重试只覆盖模型调用路径的可重试失败；没有死信队列/自动人工升级。人工回放与签发边界仍按既有产品规则。未测长期模型服务宕机下的业务容量、并发竞争压测或外部 webhook。
- 质量收口阶段未重跑 Docker；既有服务化与容器阶段容器健康/Compose HTTP 证据是较早基线，不能替代最终代码容器复验。未运行远端 GitHub Actions、未做备份恢复演练、未做跨浏览器/生产安全渗透测试。未完成项及二期后续路线详见报告第 7 章。

## 交付后状态补记（交付后补强阶段，不改写上面的决策与历史事实）

本补记只记录 ADR 生效后的实际执行。顶部“容器与远端 CI 未在本次复验”和第 4 项“工作流配置只是可复现意图”属于质量收口阶段当时口径；不修改决策、阈值、测试基线或 v2.0 冻结报告。

- **质量门禁已实际触发。** 在 v2.0 交付后的补强提交 `35891ff` 上，GitHub Actions [run 52115917202](https://github.com/AsPang06/qinghe-forecast/actions/runs/52115917202) 的既有 `verify` 全部通过。随后 `0b7340d…` 的 [run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695) `completed/success`：冻结回归、pytest（73 passed / 35 subtests）、分支覆盖 83%（门槛 80%）、Ruff、契约（29 operations / 10 app_writes / 61 schemas / 226 refs）、报告检查与 Redocly 全部成功；边界仍是单机、历史资料回归，不等于新流域精度或生产安全保证。
- **第 4 项的可复现意图增加真实执行面。** `.github/workflows/ci.yml` 的 `verify` 已运行隔离的 SQLite 双库备份、恢复、新增预报/签发/通知与重启复核，实测 `pass=true`、6.982 s、审计 15→18 条、最终完整性与哈希链 OK；独立 `container-build-and-http` 在全新 GitHub 托管 Linux runner 上执行 `docker compose build --no-cache`，实际从 Docker Hub 拉取固定摘要基镜像并构建，两服务 `healthy`，真实回环 HTTP `pass=true`、5.884 s。这是每次 CI 校验中的单机脚本演练，不是自动定时生产备份、并发一致性、灾备或高可用。
- **未变化的限制。** 本机 Windows Docker Desktop 联网构建失败及离线增量实跑记录继续保留，不能用托管 Linux runner 的成功改写；无头 Edge UI 未在本轮 CI 重跑，容量/压力/长稳、多浏览器、安全渗透、生产 TLS、外部 webhook、自动定时备份/异地灾备仍属后续。原始 JSON、日志节选、artifact 元数据与哈希见[闭环补强记录](../../_evidence/post-delivery-hardening/README.md)及[远端 CI 归档](../../_evidence/post-delivery-hardening/remote-ci/README.md)。

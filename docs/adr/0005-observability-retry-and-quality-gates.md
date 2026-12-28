# ADR-0005：可观测性、预报有界重试、水量平衡修复与质量门禁

- 状态：**已采纳（已实施）**；签核读数为本机自动化/静态门禁；2026-12-28 对当前工作树完成补充复跑与当前镜像容器 HTTP 验收，远端 CI 仍保留既有基线归档。
- 关联：[`src/qinghe/observability.py`](../../src/qinghe/observability.py)、[`src/qinghe/forecast_worker.py`](../../src/qinghe/forecast_worker.py)、[`src/qinghe/forecasting.py`](../../src/qinghe/forecasting.py)、[`src/qinghe/notifications.py`](../../src/qinghe/notifications.py)、[`src/xaj/model.py`](../../src/xaj/model.py)、[测试报告](../测试报告.md)、[RUNBOOK](../RUNBOOK.md)、[ADR-0004](0004-frozen-parameters-golden-data-and-replay.md)

## 背景

业务闭环需要的不只是接口存在：一次模型调用超时应可恢复或明确失败，失败次数与尝试次数可核对，请求/调用可关联，健康状态能说明依赖与投递问题；同时，质量修复不能靠改冻结参数或参考 DC。此前当不透水面积产流 `RIM = PE_pos × IM` 已计入总产流却仍留在蓄量中时，每个产流时段会凭空增加水量；另需一套可重复执行的门禁防止回归。

## 决策

1. **先修复守恒再核对资产**：`src/xaj/model.py` 的流域蓄水更新从 `W' = W0 + PE − (R − W_over)` 修正为 `W' = W0 + PE − (R − W_over) − RIM`，把不透水面积产流从张力水蓄量扣除。用逐时段闭合、极端输入、零雨/干旱、超容初态等专项验证；重算引擎源码指纹，冻结 CSV、16 参数、参考 DC 口径和事件划分未改。回归门禁仍是四场 `DC_current ≥ DC_reference − 0.01`。
2. **有界重试与明确终态**：`ForecastWorker` 仅为带 `retryable=True` 的瞬态模型失败重试（不可达、超时、暂不可判定作业状态、模型作业超时等），默认额外重试 `QINGHE_FORECAST_MAX_RETRIES=2`，退避 `基础秒 × 2^(n−1)`（基础默认 0.25 s）；每次尝试前持久推进 `attempt_count`，调用幂等键后缀按尝试区分，worker 停止后不再安排重试。重试耗尽或校验/结构/令牌/快照/业务异常不可重试时任务置 `failed`，保留脱敏信息且不产生产品；失败不原地复活，人工以新起报或回放恢复。并发认领/计数不一致则不可重试失败，不能覆盖终态。
3. **可关联、低泄露的可观测性**：请求响应返回 `X-Request-ID`，`access.jsonl` 追加请求方法、路径、状态、耗时；`model-calls.jsonl` 按 `forecast_id`、尝试次序列模型调用结果、时长、错误码、是否可重试/将重试。日志不记录请求体/查询串/认证头/Cookie/口令或内部令牌。`/health` 检查数据库、参数注册表、模型服务与通知投递，返回当前进程 runtime/资源与最近 500 个 HTTP 样本；这是即时诊断快照、重启清零，不是持久 APM 或 SLA。业务日监控另由受 RBAC 保护的聚合返回，合格分母缺失时不伪造 0。
4. **通知 outbox 与失败可见**：业务事件写本地通知箱，再写通知 JSONL/可配置 webhook；投递结果与重试状态单独更新，失败不反写已提交的业务结果或审计。`OperationsWorker` 周期性处理到期投递，失败进入重试/失败状态并反映于健康。外部 webhook、短信、政务网关未做生产联调。
5. **可重复门禁**：`tests/regression.py` 四场冻结回归；`pytest` 全量自动化；`coverage --branch --source=src` 分支覆盖率门槛 80%；`ruff` 静态检查；`tools/validate_contract.py` 轻量契约；`tools/check_report_v22.py` 核对 PDF 页数/锚点/文本；`tools/check_docs.py` 检查已跟踪 Markdown 的本地链接、锚点与路径可移植性。门禁失败应定位根因或如实报告，不修改冻结数据/阈值/原始证据来修绿。
6. **证据分层**：签核读数来自本机工作树实际复跑，记录于 `report/build/v22-*.log`；2026-12-28 当前工作树补充复跑单独保存在 `_evidence/current-tree-rerun-20261228/`，包括本机自动化、本地 HTTP、备份恢复/重启、既有基础 UI 与当前镜像容器 HTTP。更早的 `_evidence/` 目录保存早期阶段原生 HTTP、无头 Edge、备份恢复与 CI 结果，只在其所属版本/环境范围内有效；旧归档不验证新增调度、初态校正或删除控件，新增证据的边界见下。

## 当前验收读数与边界（2026-12 文档整理时的工作树记录）

- 全量 pytest：**82 passed、43 subtests passed、0 skipped**；coverage 报告 **84%**（3267 statements / 435 missed / 856 branches / 173 partial），门槛通过；Ruff 通过。
- 契约静态检查：**32 operations / 12 app_writes / 71 schemas / 264 refs**；四场回归 **4/4 PASS**，最大 DC 降幅约 `1.478e-05`（event3，远低于 0.01）。报告静态核验 **36 页**、目录 47/47、关键锚点 56、36/36 页可抽取文本。精确日志、读数与命令见[测试报告](../测试报告.md)。
- 2026-12-28 补充复跑：当前工作树以 `--no-cache` 重建本地镜像并在独立项目/回环端口通过黄金路径 HTTP 验收，另实际通过真实调度与游标推进、排队预报初态校正、管理员受控删除的容器 HTTP 检查；本机真实双进程 HTTP、备份恢复/重启与既有基础无头 Edge 42/42（9 张截图、0 异常）亦重跑通过。详细读数见[测试报告](../测试报告.md)与[本轮证据](../../_evidence/current-tree-rerun-20261228/README.md)。
- 未验证：新增自动调度、排队初态校正和受控删除的后端/HTTP 路径已有上述证据，但其新增工作台控件仍没有真实浏览器点击、可访问性或完整 1366×768 响应式验收；没有多 worker 共享调度、高并发压测、安全渗透、生产高可用/异地灾备、日志轮转、第三方 webhook 实网送达或 SLA 验收。本轮未触发远端托管 CI，既有无头 Edge 42/42 基线归档与旧容器 CI 结果只覆盖其所属版本/环境。
- 实施位置：上述 `observability.py`、`forecast_worker.py`、`operations_worker.py`、`notifications.py`、`model_service.py`、`xaj/model.py`、`tools/`、`.github/workflows/ci.yml`；回归与重试/日志/通知测试见 `tests/`。

## 后果

- 正面：瞬态故障可在有限预算内恢复且每次尝试可核对；错误状态不会被伪装成功；审计/健康/日志分别面向业务追溯、依赖诊断与请求关联；水量守恒修复有专项证据。
- 代价：有限重试增加最坏延迟且不提供刚好一次外部副作用；进程内指标无持久历史、无轮转；单机 SQLite/线程模型不能推论到分布式可靠性。生产化仍需外部队列或锁、集中日志/指标、备份策略、加密与密钥管理、压测和渗透测试。
- 未选方案：无限重试或原地复活失败任务（阻止终态核对与掩盖系统性故障）；静默吞掉模型瞬态异常（失去业务可见性）；删除冲突约束/降低覆盖率或回归门禁来“修绿”（破坏审计与数值基线）。

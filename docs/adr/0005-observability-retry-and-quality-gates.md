# ADR-0005：可观测性、有界重试、数值守恒与质量门禁

- 状态：**已采纳（已实施）**。
- 关联：[`src/qinghe/observability.py`](../../src/qinghe/observability.py)、[`src/qinghe/forecast_worker.py`](../../src/qinghe/forecast_worker.py)、[`src/qinghe/forecasting.py`](../../src/qinghe/forecasting.py)、[`src/qinghe/notifications.py`](../../src/qinghe/notifications.py)、[`src/xaj/model.py`](../../src/xaj/model.py)、[测试报告](../测试报告.md)、[运行手册](../RUNBOOK.md)、[ADR-0004](0004-frozen-parameters-golden-data-and-replay.md)。

## 背景

洪水预报系统需要的不只是“接口存在”，而是一条可以值守和追溯的业务链：模型调用瞬态失败时应有边界清晰的重试与终态，尝试次数和失败原因可核对；请求与模型调用可以关联，健康状态能说明依赖及通知投递问题；数值计算必须保持水量守恒；质量门禁必须可重复执行，且不能用修改冻结参数、参考 DC 或原始记录的方式换取通过。

## 决策

1. **数值正确性由守恒约束定义。** `src/xaj/model.py` 的流域蓄水更新采用
   `W' = W0 + PE − (R − W_over) − RIM`。不透水面积产流 `RIM = PE_pos × IM` 已计入总产流，因此同时从张力水蓄量扣除。逐时段闭合、极端输入、零雨/干旱、超容初始状态归一化、指标边界和不透水面积产流均有专项测试；引擎源码指纹随实现重算，冻结 CSV、16 个参数、参考 DC 口径和事件划分保持不变。
2. **有界重试与清晰终态。** `ForecastWorker` 只为 `retryable=True` 的瞬态模型失败重试（不可达、超时、暂不可判定作业状态、模型作业超时等）。默认额外重试 `QINGHE_FORECAST_MAX_RETRIES=2`，总尝试次数为 1 + 额外重试；退避为基础秒数 `× 2^(n−1)`（基础默认 0.25 秒）。每次尝试前持久推进 `attempt_count`，调用幂等键按尝试区分（首次 `qhm-{forecast_id}`，后续带 `-r{n}`），worker 停止后不再安排重试。重试耗尽，或校验、结构、令牌、快照、业务一致性异常不可重试时，任务进入 `failed`，保留脱敏信息且不产生产品。失败不原地复活，人工通过新起报或回放恢复；并发认领或计数不一致以不可重试失败结束，不覆盖终态。
3. **可关联、低泄露的可观测性。** 响应返回 `X-Request-ID`；`access.jsonl` 追加方法、路径、状态、耗时与请求标识；`model-calls.jsonl` 按 `forecast_id` 与尝试序号记录调用结果、时长、错误码、是否可重试及是否将重试。日志不记录请求体、查询串、认证头、Cookie、口令或内部令牌。`/health` 检查数据库、参数注册表、模型服务与通知投递，返回当前进程 runtime/资源与最近 500 个 HTTP 样本；它是即时诊断快照、重启清零，不是持久 APM 或容量 SLA。业务日统计另由受 RBAC 保护的聚合提供，缺少合格分母时返回 `null`，不伪造为 0。
4. **通知 outbox 与失败可见。** 业务事件先写本地通知箱，再写通知 JSONL 或可配置 webhook；投递状态单独更新，投递失败不回写已提交业务或审计。`OperationsWorker` 周期性处理到期投递并保留重试状态，失败反映在健康检查中。企业微信群机器人 webhook 已完成真实值班群告警与端到端时延演练（归档证据 `_evidence/r8-wecom-latency/`）；短信、政务网关等其他第三方渠道未做生产联调。
5. **可重复的质量门禁。** `tests/regression.py` 执行四场冻结回归；`pytest` 运行全量自动化；`coverage --branch --source=src` 要求分支综合覆盖率不低于 80%（门禁阈值不变，增量 I1/I2 与企业微信通知并新增 R4 用例后重测为 86%）；Ruff 检查代码风格与常见错误；`tools/validate_contract.py` 检查 OpenAPI、角色矩阵与信任边界（当前 42 operations / 17 app_writes / 84 schemas / 348 refs）；`tools/check_report_v23.py` 为归档 v2.3 报告核对脚本（页数、目录、书签、结构、字体与文本），`tools/build_report_v4.py` 与 `tools/check_report_v4.py` 负责现行 v4.0 报告构建、DOCX/PDF 核验及 50/50 项检查（日志 `report/build/v40-build.log`、`v40-report-check.log`）；`tools/check_docs.py` 检查现行 Markdown 的链接、标题锚点、可移植性、统一编号与关键事实。质量阈值改由配置读取并启动校验属于部署参数配置化，不改变默认规则、冻结数值内核、参考资料或门禁阈值；门禁失败须定位原因并修正实现或如实报告，不修改冻结数据、阈值或原始记录换取通过。
6. **验证可复现且边界透明。** 质量门禁由脚本与 CI 工作流承载。测试与运行记录保存原始日志、结果 JSON 与必要截图，覆盖本机自动化、静态核验、本机双进程 HTTP、无头 Edge 基础 UI 与课程 UC3 历史场次复盘 UI、单机备份恢复/重启和本地 Docker HTTP 验证。验证结论只适用于对应版本、环境和范围；新增控件未验证的浏览器交互、远端 CI 状态及生产化边界须在测试报告中明确说明；归档读数与当前提交实测须分别标注。

## 结果与代价

- **正面结果：** 2026-12-29 当前提交实测：全量 pytest **103 项通过**（60 个子测试，课程 UC3 `tests/test_uc3_review.py` 5 项，增量 I1/I2 `tests/test_day30_increments.py` 8 项，企业微信通知 4 项，R4 参数集登记与灰度/回滚 `tests/test_r4_rollout.py` 4 项），重测分支综合覆盖率 **86%**（`--fail-under=80` 通过），Ruff 通过；OpenAPI 轻量检查 **42 operations / 17 app_writes / 84 schemas / 348 refs** 通过；无头 Edge 课程 UC3 对比与误差分析流程 `UI_E2E_OK checks=23 screenshots=1`、基础工作台回归 `UI_E2E_OK checks=42 screenshots=9`、新增控件 `UI_E2E_OK checks=24 screenshots=3`。归档结果：四场冻结回归 4/4、本机双进程 HTTP、备份恢复/重启与本地 Docker 容器 HTTP 验证通过。R4 运行期参数集版本登记、任务级灰度/晋升/回滚已完成后端 API、存储约束、模型服务校验、契约、自动化与管理员 API 演示（无新增浏览器 UI），已合并推送 `main` 且 GitHub Actions run#30 双作业通过；R7 以通过 CI 的收口提交、`m4-final` 标签与[收口交接记录](../handover/04-R7收口冲刺与最终交接.md)为准；R9 裁剪口径与证据状态见[测试报告](../测试报告.md)§10；精确读数、证据与限制以[测试报告](../测试报告.md)为准。
- **代价：** 有限重试增加最坏延迟，不提供分布式事务或“刚好一次”外部副作用；进程内指标无持久历史、无轮转；单机 SQLite 与线程模型不能推论到分布式可靠性。生产化仍需外部队列或锁、集中日志/指标、备份策略、加密、密钥管理、压力与安全验证。
- **未选方案：** 无限重试或原地复活失败任务（妨碍终态核对并可能掩盖系统故障）；静默吞掉模型瞬态异常（失去可观测性）；删除冲突约束、降低覆盖率或回归门禁来“修绿”（破坏审计与数值基线）。

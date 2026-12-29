# 交接包：二期收口与最终交接

> 截至 2026-12-29，R1–R6、R8、R9 已收口，R7 已以通过 CI 的 v4.0 收口提交与 `m4-final` 标签封版。当前交接请先读 [R7 收口冲刺与最终交接](04-R7收口冲刺与最终交接.md)；本目录 `01`–`05` 号旧页保留 R4 之前的历史状态，仅作追溯。

## 30 秒结论

- `main` 已包含 R4 实现与 R6/R8/R9 证据；代码基线 `f6bec29` 的 GitHub Actions **run #30** 双作业（`verify`、`container-build-and-http`）成功，v4.0 收口提交再次通过 CI 后打 `m4-final`。
- 最新本地门禁：**103 passed / 60 subtests passed / 0 failed / 0 skipped**，分支覆盖率 **86%**（门禁 80%），Ruff 通过；契约 **42 operations / 17 app_writes / 84 schemas / 348 refs**；文档 **DOCS_CHECK_OK**；报告 v4.0 核验 **50/50 PASS**。
- 现行报告为 [总结报告 v4.0](../../report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf)（[DOCX](../../report/青河流域洪水预报系统（二期）总结报告_v4.0.docx)）：122 页、附录 A–G、59 个编号表题（含非编号布局表共 64 张）、25 张图、目录 74/74、书签 143 条、44 种字体全部嵌入。
- 现行口径以根目录 [README](../../README.md)、[SRS](../SRS.md)、[测试报告](../测试报告.md)、[运行手册](../RUNBOOK.md) 与 [R7 收口交接](04-R7收口冲刺与最终交接.md) 为准。

## R1–R9 状态看板

| 编号 | 工作包 | 状态 | 证据 |
|---|---|---|---|
| R1 | 运行阈值配置化 | 完成 | 阈值/超时/精度/监控滚动天数环境变量化；见 [I1/I2 增量记录](05-I1-I2增量记录.md)（历史记录） |
| R2 | 范围异常与跳变质控 | 完成 | 闭区间范围、严格大于跳变阈值、P1 隔离与旧库迁移 |
| R3 | 课程 UC3 误差分析导出与对比 | 完成 | 后端 5 项测试、UI `checks=23 screenshots=1`；见 [UC3 证据](../../_evidence/forecast-review/README.md) |
| R4 | 参数集版本登记与灰度切换 | 完成 | 后端 API、存储约束、模型服务校验、契约、4 项 R4 测试、管理员 API 演示；无新增浏览器 UI；见 [R7 收口交接](04-R7收口冲刺与最终交接.md) |
| R5 | 课件—SRS—测试追溯矩阵 | 完成 | 统一编号与追溯矩阵；`tools/check_docs.py` 通过 |
| R6 | 新增控件真实浏览器 E2E | 完成 | 无头 Edge `checks=24 screenshots=3`；见 [R6 证据](../../_evidence/r6-browser-controls/README.md) |
| R7 | 最终远端 CI 与 `m4-final` 封版 | 完成 | run #30 双作业成功；v4.0 收口提交通过 CI 并打 `m4-final`；见 [R7 收口交接](04-R7收口冲刺与最终交接.md) |
| R8 | 真实值班群通知与 5 分钟时延 | 完成 | 企业微信群机器人真实送达质控 P1 告警，端到端约 0.417 秒；见 [R8 证据](../../_evidence/r8-wecom-latency/README.md) |
| R9 | 非功能验收与边界确认 | 完成（裁剪后） | 本机回环压测数据已归档；99.9% 可用率与 5 年留存经小组决定移出验收范围，见 [裁剪确认](../../_evidence/r9-nfr/teacher-confirmation.md)；不表述为已验收 |

## 文档导航

1. [R7 收口冲刺与最终交接](04-R7收口冲刺与最终交接.md)：当前交付状态、验证读数、封版记录与已知边界。
2. [SRS](../SRS.md)：UC1–UC5、FR-01–FR-28、E-01–E-04、NFR-01–NFR-06。
3. [测试报告](../测试报告.md)：自动化、覆盖率、浏览器、企业微信与 R9 证据口径。
4. [运行手册](../RUNBOOK.md) / [总体架构](../architecture.md) / [领域模型](../domain-model.md) / [OpenAPI](../../openapi.yaml)。
5. 历史页：`01`–`05` 号文件为 R4 之前交接快照，仅用于了解当时缺口与增量计划，不代表当前未完成事项。

## 交付与复核

- 证据日志位于 [report/build](../../report/build)：`uc4-pytest.log`、`uc4-coverage.log`、`uc4-ruff.log`、`uc4-contract.log`、`r4-rollout.log`、`r4-demo.log`、`r4-docs.log`、`v40-build.log`、`v40-report-check.log`。
- 原始证据索引：[课程 UC3](../../_evidence/forecast-review/README.md)、[R6](../../_evidence/r6-browser-controls/README.md)、[R8](../../_evidence/r8-wecom-latency/README.md)、[R9](../../_evidence/r9-nfr/README.md)。
- 已知边界：单机 SQLite / Docker 演示部署；无生产 TLS、高可用、分布式调度、异地灾备、自动定时备份、跨浏览器矩阵或安全渗透结论；课程选做 O1/O3 未实现，O2 无超警自动判别；R4 无浏览器 UI，模型代码/结构不运行期注册。

## 不可逾越的约束

- **冻结数值基线：** 不修改 `src/xaj/`、16 个参数、黄金 CSV、参考 DC 或事件划分；新能力在 `src/qinghe/` 或工具层实现。
- **不伪造读数：** 只陈述已运行且证据存在的门禁与结果；未实测的生产化能力明确标注为边界。
- **凭据与隐私：** webhook 地址、机器人密钥、口令、令牌只从环境变量或本地密钥配置读取，不入库、不写日志、不放入报告或 `_evidence`。
- **可移植文档：** 仓库文档只使用相对链接与仓库内路径；`tools/check_docs.py` 对当前文档持续生效。

## 相关入口

- [README](../../README.md) / [运行手册](../RUNBOOK.md) / [测试报告](../测试报告.md) / [SRS](../SRS.md)
- [架构](../architecture.md) / [领域模型](../domain-model.md) / [OpenAPI](../../openapi.yaml)
- [总结报告 v4.0](../../report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf) / [构建日志目录](../../report/build)

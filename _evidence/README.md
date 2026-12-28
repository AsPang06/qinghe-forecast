# 实施阶段证据索引

本目录按实施阶段归档原始证据。目录名使用阶段主题，不使用具体日期或时刻；每个阶段目录的 `README.md` 是该阶段的证据入口，说明范围、环境、命令、结果和适用边界。本索引按阶段排列，不代表旧阶段可以作为当前版本的验收依据。

## 阶段索引

| 阶段 | 证据状态 | 主要记录范围 | 入口 |
|---|---|---|---|
| 基线建立 | 历史阶段记录 | 初版质量门禁、冻结回归、契约与报告核验 | [`README.md`](baseline-establishment/README.md) |
| 核心业务贯通 | 历史阶段记录 | 手工起报、权限、回放与基础工作台的真实 HTTP/UI 验证 | [`README.md`](core-workflow-integration/README.md) |
| 业务闭环与签发 | 历史阶段记录 | 预报签发与更正、质控告警、监控审计与部署配置 | [`README.md`](business-control-and-issuance/README.md) |
| 模型服务容器化 | 历史阶段记录 | 独立模型服务、Compose 定义、容器构建与双服务 HTTP | [`README.md`](model-service-containerization/README.md) |
| 质量收口 | 历史阶段记录 | 水量平衡、可观测性、预报重试与质量门禁 | [`README.md`](quality-hardening/README.md) |
| 最终交付 | 历史阶段记录 | 最终签核门禁、真实 HTTP、无头 Edge 与报告核验 | [`README.md`](final-delivery/README.md) |
| 交付后补强 | 历史阶段记录 | 增量容器、隔离运行、备份恢复与远端 CI 补强 | [`README.md`](post-delivery-hardening/README.md) |
| 调度预报增量 | 历史阶段记录 | v0.2.0 自动调度、排队初态校正与后续规范化复验 | [`README.md`](scheduled-forecast-increment/README.md) |
| 交付后补充复验 | 当前工作树补充复验 | 本机质量门禁、双进程 HTTP、备份恢复/重启、既有基础 UI 与当前镜像容器 HTTP | [`README.md`](post-delivery-revalidation/README.md) |

## 阶段归档约定

1. 新证据使用 `<阶段主题>/` 命名，例如 `post-delivery-revalidation/`；文件名采用 `<类型>-<对象>.<扩展名>` 或 `ui-<页面>.png`，不使用具体日期或时刻。
2. 每个阶段目录提供 `README.md`，按阶段写明：目标与范围、环境、命令或步骤、结果、限制与边界、文件清单。结果表只列可复核的读数，不把执行时刻或耗时写成固定结论。
3. 原始日志和 JSON 由脚本直接产生，其中的机器时间字段按原样保留，不用于目录命名、标题或现行文档叙事；历史阶段记录不改写原始读数。
4. 只有明确标注为当前补充复验的阶段可补充说明当前工作树状态；旧阶段仍是其所属范围的历史证据。报告签核归档 `report/build/v22-*` 不被补充证据覆盖。
5. 含数据库、会话、独立备份/恢复目录或浏览器 profile 的运行输出不纳入版本库；历史备份恢复目录由 `.gitignore` 忽略。

当前交付状态与验证边界以 [README](../README.md)、[运行手册](../docs/RUNBOOK.md)、[测试报告](../docs/测试报告.md) 和[交付后补充复验阶段记录](post-delivery-revalidation/README.md)为准。

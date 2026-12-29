# 验证证据索引

本目录保存系统各验证主题的原始运行证据。目录按验证主题组织，不使用具体日期或时刻；每个目录的 `README.md` 说明其采集环境、命令、结果与适用边界。证据附件用于复核数据来源，现行系统成果与验证结论以 [README](../README.md)、[运行手册](../docs/RUNBOOK.md) 和[测试报告](../docs/测试报告.md) 为准。

## 主题索引

| 验证主题 | 覆盖范围 | 入口 |
|---|---|---|
| 初版质量门禁 | 冻结回归、契约与初版报告核验 | [`README.md`](baseline-establishment/README.md) |
| 核心业务贯通 | 手工起报、权限、回放与基础工作台的真实 HTTP/UI 验证 | [`README.md`](core-workflow-integration/README.md) |
| 业务闭环与签发 | 预报签发与更正、质控告警、监控审计与部署配置 | [`README.md`](business-control-and-issuance/README.md) |
| 模型服务容器化 | 独立模型服务、Compose 定义、容器构建与双服务 HTTP | [`README.md`](model-service-containerization/README.md) |
| 质量收口 | 水量平衡、可观测性、预报重试与质量门禁 | [`README.md`](quality-hardening/README.md) |
| 系统综合验收 | 综合门禁、真实 HTTP、无头 Edge 与报告核验 | [`README.md`](final-delivery/README.md) |
| 容器与恢复补强 | 增量容器、隔离运行、备份恢复与远端 CI | [`README.md`](post-delivery-hardening/README.md) |
| 自动调度增量 | v0.2.0 自动调度、排队初态校正与规范化验证 | [`README.md`](scheduled-forecast-increment/README.md) |
| 运行验证 | 本机质量门禁、双进程 HTTP、备份恢复/重启、基础 UI 与本地 Docker 容器 HTTP | [`README.md`](post-delivery-revalidation/README.md) |
| 新增控件浏览器验收 | 自动调度游标、queued 初态校正、受控删除及权限/错误路径的无头 Edge 验收 | [`README.md`](r6-browser-controls/README.md) |
| 真实值班群告警时延 | 企业微信群机器人真实送达与「投放→群内可见」时延 | [`README.md`](r8-wecom-latency/README.md) |
| 非功能要求验收 | 压测/并发/资源原始读数与 99.9%/5 年留存裁剪口径 | [`README.md`](r9-nfr/README.md) |

## 证据组织约定

1. 新证据按 `<验证主题>/` 命名，例如 `post-delivery-revalidation/`；文件名采用 `<类型>-<对象>.<扩展名>` 或 `ui-<页面>.png`，目录名、文件名和正文不使用具体日期或时刻。
2. 每个目录提供 `README.md`，说明范围、环境、命令或步骤、结果、限制与边界、文件清单。结果表只列可复核的读数，不把执行时刻或耗时写成固定结论。
3. 原始日志和 JSON 由脚本直接产生，其中的机器时间字段按原样保留，不用于目录命名、标题或现行文档叙事；不对原始读数作修饰。
4. 报告核验记录 `report/build/v22-*`、`report/build/v23-*` 保持原样，不被补充证据覆盖；验证结论须与对应版本、环境和范围一同引用。
5. 含数据库、会话、独立备份/恢复目录或浏览器 profile 的运行输出不纳入版本库，原始备份恢复目录由 `.gitignore` 忽略。

当前系统能力、验证结果与边界以[根 README](../README.md)、[运行手册](../docs/RUNBOOK.md)和[测试报告](../docs/测试报告.md)为准；本目录提供可追溯的原始证据。

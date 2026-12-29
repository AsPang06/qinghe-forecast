# 验证证据索引

本目录保存最终交付的验证结果附件。最终门禁与数值口径以 [测试报告](../docs/测试报告.md)、[SRS](../docs/SRS.md) 和 [DELIVERY](../docs/DELIVERY.md) 为准。

| 验证主题 | 说明 | 关键结果 |
| --- | --- | --- |
| [业务闭环与四角色权限](business-control-and-issuance/README.md) | 后端 HTTP、权限、UI 与冻结回归 | HTTP 全链路通过；基础工作台 `checks=42 screenshots=9`；四场回归通过 |
| [课程 UC3 历史场次复盘](forecast-review/README.md) | 只读对比、逐时段 CSV、误差分析 CSV | `checks=23 screenshots=1`；对比图含 10 项指标差、40 个时段过程线 |
| [模型服务与容器化](model-service-containerization/README.md) | 容器构建、双服务健康、容器内真实模型流程 | 双服务 `healthy`；容器 HTTP 端到端通过 |
| [运行验证与备份恢复](post-delivery-revalidation/README.md) | 本机 HTTP、容器、UI、备份恢复与门禁 | 业务闭环、容器验证、备份恢复演练均通过 |
| [调度、初态校正与受控删除控件](r6-browser-controls/README.md) | 无头 Edge 浏览器验收 | `checks=24 screenshots=3`；管理员成功路径、`403`、`409` 路径通过 |
| [企业微信通知时效](r8-wecom-latency/README.md) | 质控 P1 告警经企业微信群机器人真实送达 | 端到端约 0.417 秒；通知渠道含 `wecom` |
| [性能与资源实测](r9-nfr/README.md) | 本机回环负载与并发 | 单场均耗时 149 ms、p95 158 ms；并发 5/5 成功；应用 RSS 41 MB |
| [自动调度与初态校正](scheduled-forecast-increment/README.md) | 自动调度、排队初态校正与受控删除的验证入口 | 自动化、契约与浏览器验证记录 |

所有原始 JSON、日志与截图均为对应验证的实际输出，不改变业务实现或验收口径。

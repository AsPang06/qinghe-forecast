# 运行验证与备份恢复

本目录记录本机双进程、容器运行、基础工作台 UI、备份恢复与门禁的验证结果。

## 关键结果

- 本机双进程 HTTP：`runtime/local-http-e2e.json` 中 `pass=true`，四角色 RBAC、方案、起报、复核、签发、回放、更正、质控、监控、审计与通知全部通过，通知 7 条全部投递。
- 容器运行：`container/http-e2e.json` 记录容器环境 HTTP 全链路通过；`container/governance-schedule.json`、`container/initial-state.json` 记录方案治理、调度与排队初态校正结果。
- 基础工作台 UI：`runtime/ui-evidence/ui-e2e.json` 为 `checks=42 screenshots=9`，9 张截图见 `runtime/ui-evidence/ui-*.png`。
- 备份恢复演练：`runtime/backup-restore-result.json` 中 `pass=true`，完成 SQLite 在线备份、隔离恢复、模式/外键/审计链校验、新增业务与重启后读取。
- 自动化与静态门禁：`local/` 下保存 pytest、覆盖率、Ruff、契约与文档检查日志；`local/regression.json` 记录四场冻结回归通过。

## 附件

- `runtime/`：HTTP、UI、备份恢复的原始结果与截图。
- `container/`：容器 HTTP 与治理/调度/初态结果。
- `local/`：黄金路径与门禁日志。

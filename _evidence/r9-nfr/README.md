# R9 非功能要求验收证据

本目录保存 R9「非功能要求验收与边界确认」的运行证据：性能/并发/资源占用的原始读数，以及 99.9% 可用率与 5 年留存两项模糊指标的删除决定。

## 范围

- 性能/并发/资源：`scripts/r9_load_test.py` 在独立 uvicorn 进程 + 独立模型服务上实测单场全流程耗时、并发 5 任务与资源占用。
- 时效：异常告警端到端时延见 `_evidence/r8-wecom-latency/`（约 0.4 秒）。
- 故障恢复：`scripts/backup_restore_drill.py`（归档证据见 `_evidence/post-delivery-revalidation/`）。
- 可用率 99.9% 与审计 5 年留存：超出课程原型目标，已由小组决定从验收范围删除（见 `teacher-confirmation.md`）。

## 环境与命令

- 环境：Windows 11、Python 3.14；应用与模型服务独立进程、临时 SQLite；预报 worker 轮询 0.05 s。
- 命令：`python -X utf8 scripts/r9_load_test.py`。

## 结果

- 单场全流程耗时 5 次 `[137, 127, 187, 140, 158]` ms，均值 149 ms、p95 158 ms；并发 5/5 成功、总墙钟 500 ms；应用 RSS 41 MB、应用库 1.1 MB。
- 详细原始读数见 `load-result.json` 与 `load-table.md`。

## 限制与边界

- 本机回环环境，非生产参考硬件；单次采样，未做长稳、容量或故障注入。
- 99.9% 可用率与 5 年留存两项已由小组决定从验收范围删除，不作为考核项（见 `teacher-confirmation.md`）。

## 文件清单

| 文件 | 说明 |
|---|---|
| `load-result.json` | 压测/并发/资源原始读数 |
| `load-table.md` | 压测指标汇总表 |
| `teacher-confirmation.md` | 已实测原始数据与两项模糊指标（99.9% 可用率、5 年留存）的删除决定 |

# 交付与验收记录

> 日期：2026-12-31（Asia/Shanghai）　|　范围：`main` 当前交付版本、自动化证据与总结报告 v4.2。

## 1. 交付结论

青河流域洪水预报系统（二期）已完成需求、实现、契约、自动化测试、浏览器验证、容器验证、文档与总结报告交付，并通过 GitHub Actions 的 `verify` 与 `container-build-and-http` 两个作业。当前 `main` 已通过 GitHub Actions 的 `verify` 与 `container-build-and-http` 两个作业；`m4-final` 为前期交付里程碑标签，v4.2 报告与证据更新不改变源码，交付以当前源码与 v4.2 报告核验为准。

| 项目 | 交付值 |
|---|---|
| 应用与契约版本 | `0.2.0` |
| 总结报告 | v4.2（DOCX 与 PDF） |
| 自动化测试 | 109 passed、60 subtests passed、0 failed、0 skipped |
| 分支覆盖率 | 86%（要求不低于 80%） |
| OpenAPI 契约 | 44 operations / 18 app_writes / 88 schemas / 365 refs |
| 数据模型 | 27 张表、28 个不可变触发器 |
| 远端流水线 | `verify` 与 `container-build-and-http` 均通过 |
| 封版标签 | `m4-final`（前期里程碑标签，指向当时通过流水线的提交）；v4.2 报告以当前源码与 `report/build/v42-report-check.log` 为准 |

## 2. 交付范围

| 能力域 | 交付内容 |
|---|---|
| 资料与质控 | 黄金资料与来报入库、不可变批次与观测、范围/跳变阈值配置、P1 质控告警、确认与隔离 |
| 模型与参数治理 | 模型版本启动只读登记；参数集版本启动与运行期追加登记；灰度、比例调整、晋升、回滚；按任务稳定分桶 |
| 方案与调度 | 方案创建、修订、激活、停用、回滚、受控删除；手工、每日、汛期调度；游标推进与前序依赖 |
| 预报流水线 | 手工起报、回放、排队期初态校正、独立模型服务计算、有界重试、指标与过程线冻结 |
| 产品与复盘 | 复核、退回、签发、更正链、只读对比、逐时段与误差分析 CSV 导出 |
| 通知与运维 | 业务事件通知、超警自动判别与预警推送（可配置警戒/保证流量阈值、预警查询/确认/审计）、企业微信群机器人、健康检查、JSONL 日志、单机备份恢复、容器部署 |
| 安全与审计 | 四角色 RBAC、会话、幂等与冲突语义、哈希链审计、不可变触发器 |
| 工程质量 | 109 项自动化测试、分支覆盖率门禁、Ruff、OpenAPI 契约、文档与报告核验、CI 双作业 |

## 3. 关键验证结果

| 门禁 | 结果 | 证据 |
|---|---|---|
| pytest | 109 passed、60 subtests passed、0 failed、0 skipped | [v41-pytest.log](../report/build/v41-pytest.log) |
| coverage | TOTAL 86%，4121 statements / 485 missed / 1130 branches / 229 partial，`--fail-under=80` 通过 | [v41-coverage.log](../report/build/v41-coverage.log) |
| Ruff | 全部通过 | [v41-ruff.log](../report/build/v41-ruff.log) |
| 契约与权限 | 44 operations / 18 app_writes / 88 schemas / 365 refs | [v41-contract.log](../report/build/v41-contract.log) |
| 四场冻结回归 | 4/4 PASS，最大 DC 降幅 `1.478e-5`，门限 0.01 | [v41-regression.json](../report/build/v41-regression.json) |
| 真实模型参数版本演示 | 参数登记、幂等、灰度分桶、模型校验、晋升、回滚、历史冻结与审计通过 | [r4-rollout.log](../report/build/r4-rollout.log)、[r4-demo.log](../report/build/r4-demo.log) |
| 基础工作台 E2E | `UI_E2E_OK checks=42 screenshots=9` | [UI 结果](../_evidence/forecast-review/regression-ui/ui-e2e.json) |
| 自动调度、初态校正与删除控件 E2E | `UI_E2E_OK checks=24 screenshots=3` | [控件测试结果](../_evidence/r6-browser-controls/ui-e2e.json) |
| 课程 UC3 历史场次复盘 E2E | `UI_E2E_OK checks=23 screenshots=1` | [对比与导出测试结果](../_evidence/forecast-review/ui-e2e.json) |
| 企业微信通知 | 真实值班群送达质控 P1 告警，端到端约 0.417 秒 | [企业微信通知证据](../_evidence/r8-wecom-latency/README.md) |
| 超警预警（O2 增量） | 阈值配置校验、预报模拟流量超警判别（最高超阈值级别）、事件通知入箱/投递、未超阈值不误报、查询/确认 RBAC/幂等/审计 6 项自动化通过；监控页超警预警面板已补拍（47 项检查/11 张截图） | [v41-o2.log](../report/build/v41-o2.log)；[O2 面板证据](../_evidence/o2-warning-ui/README.md)；`tests/test_o2_warning.py` |
| 本机 HTTP 与备份恢复 | 黄金路径通过，通知 7 条全部投递；备份恢复后指纹一致、审计链 18 条 | [HTTP/恢复证据](../_evidence/post-delivery-revalidation/README.md) |
| 容器验证 | 双服务 healthy，黄金路径、删除、自动调度、排队初态校正通过；CI 容器作业通过 | [容器证据](../_evidence/model-service-containerization/README.md) |
| 文档与报告 | `DOCS_CHECK_OK`；`check_report_v4.py` 52/52 通过（v4.2） | [报告核验](../report/build/v42-report-check.log) |

## 4. 交付物

- 运行代码：`src/xaj/`、`src/qinghe/`、`web/index.html`。
- 契约与部署：`openapi.yaml`、`Dockerfile`、`compose.yaml`、`.github/workflows/ci.yml`。
- 测试与证据：`tests/`、`scripts/`、`_evidence/`、`report/build/`。
- 文档：根目录 [README](../README.md)、[SRS](SRS.md)、[总体架构](architecture.md)、[领域模型](domain-model.md)、[测试报告](测试报告.md)、[运行手册](RUNBOOK.md)、[ADR](adr/0001-modular-monolith-and-model-service.md) 与 [总结报告 v4.2 PDF](../report/青河流域洪水预报系统（二期）总结报告_v4.2.pdf)。

## 5. 验证边界

- 系统面向单机 SQLite 与 Docker 演示部署，不提供生产 TLS、反向代理、多节点高可用、分布式调度、异地灾备、自动定时备份、跨浏览器矩阵或安全渗透结论。
- 必做 M1–M5 与选做 O4 已交付；O2 预警推送（超警自动判别 + 消息通知）已并入 `main`，阈值配置在 `configs/warning/thresholds.yaml`（判别对象为预报模拟流量，不含外部应急联动系统/短信网关）；O1 实时校正、O3 集合预报未实现；整点数据 10 分钟内自动入库未实现。
- 99.9% 可用率与 5 年审计保留移出验收范围，不表述为已满足。
- 本机回环负载读数（单场 137–187 ms、均值 149 ms、p95 158 ms、并发 5/5、墙钟 500 ms、RSS 41 MB）不是生产 SLA。
- 参数集版本登记与灰度/回滚为后端 API、契约与自动化验证，不提供浏览器点击界面；模型代码/结构不可运行期登记。
- 无头 Edge 验证覆盖基础业务、调度/初态/删除控件、课程 UC3 对比导出与 O2 预警面板，不构成完整可访问性、移动端或生产值班体系验收。

## 6. 复核命令

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src;tests'
python -X utf8 tests/regression.py
python -X utf8 -m pytest tests -q
python -X utf8 -m coverage run --branch --source=src -m pytest tests -q
python -X utf8 -m coverage report -m --fail-under=80
python -X utf8 -m ruff check .
python -X utf8 tools/validate_contract.py
python -X utf8 tools/check_docs.py
python -X utf8 tools/check_report_v4.py
```

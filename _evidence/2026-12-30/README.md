# 2026-12-30 证据索引与最终交付复核

本目录是 **12/30 最终交付工作包**的原始取证与索引。`date=2026-12-30` 是工作包标识；部分 `recorded_at`、`started_at` 和业务 `business_date` 来自本机实际 UTC/北京时间，保留原值，不为对齐目录名改写。历史 [`2026-12-26`](../2026-12-26/README.md) 至 [`2026-12-29`](../2026-12-29/README.md) 目录是各自阶段记录，不覆盖、不补写成最终结果。

> **仓库精简说明：** 本目录保留原始读数与证物文件。索引里提到的旧版报告、旧生成/核验工具与旧页码映射已退出当前树，归档在 Git 历史提交 `f1b5b23`；相应失效链接改为归档路径说明，不改变当时的验收结论。

## 1. 最终结论与边界

- **本地实测通过：** Windows 11 / Python 3.14.8，原生两独立 uvicorn 进程（app 与真实 model-service），临时端口、临时 SQLite；真实回环 HTTP 与无头 Edge（CDP）。冻结回归 4/4；`pytest` 73 passed、35 subtests passed，39.47 s；分支覆盖率 83%（阈值 80%）；Ruff `All checks passed!`；轻量契约 PASS；真实 HTTP 黄金路径 PASS，6.871 s；浏览器 42/42、9 张截图，约 18.760 s。报告 **v2.0** 由 Microsoft Word 渲染为 53 页 PDF，目录 47/47 匹配，68 组文本锚点通过，53/53 页可抽取文本。
- **门槛与条件：** 测试通过工作区 `_probe/pylibs` 的 `PYTHONPATH` 使用已安装的测试/检查库；运行时以 `requirements.lock` 为准。UI 用固定路径 Microsoft Edge；HTTP 与 UI 都只走回环地址，不是容量、压力、安全、多浏览器或高可用测试。
- **没有在最终版本重跑：** Docker Compose 最终增量、远端 GitHub Actions、Redocly 在线 lint、备份恢复/重建或故障演练、生产部署、外部 webhook。历史 [`2026-12-26`](../2026-12-26/README.md) 第 5 节与 12/28 工作包记录的是当时 Docker Desktop/WSL2 实际构建并启动 Compose、两服务 healthy 和 Compose HTTP 通过；那是容器路线历史证据，不代替原始双进程 + Edge 的最终验收，也不作最终镜像已重验的声明。12/30 只做本地最终门禁。
- **最终成稿：** 旧版总结报告 PDF v2.0（`report/青河流域洪水预报系统（二期）总结报告_v2.0.pdf`，归档于 Git 历史 `f1b5b23`） · DOCX v2.0（同名 `.docx`，同一归档）；文控 [SRS QH-SRS-001](../../docs/SRS.md)（v0.1 冻结需求原文 + 12/29 附录 A + 12/30 最终回注附录 B）、[测试与验收报告 v2.0](../../docs/测试报告.md)、[RUNBOOK v2.0](../../docs/RUNBOOK.md)、[根 README](../../README.md)。本地发布标签 `v2.0-final`；离线备份位于工作区外本地目录 `..\backup\2026-12-30\`（不随仓库发布）。

## 2. 质量门禁原始结果

完整命令、开始时间和退出码见 [`logs/gate-exit-codes.json`](logs/gate-exit-codes.json)；六项退出码全部 0，`all_passed=true`。

| 检查 | 原始文件 | 原始读数 |
|---|---|---|
| 冻结回归 | [`logs/regression.log`](logs/regression.log) · [`logs/regression.json`](logs/regression.json) | event1 DC 0.99973309（参考 0.99973805，降幅=参考−当前 +4.959e-06，RMSE 1.227）；event2 DC 0.99838818（参考 0.99838771，−4.761e-07，RMSE 9.158）；event3 DC 0.99971539（参考 0.99973017，+1.478e-05，RMSE 3.094）；event4 DC 0.99906088（参考 0.99905639，−4.490e-06，RMSE 3.488）。逐场降幅门限 0.01，结论 4/4 PASS。 |
| pytest | [`logs/pytest-full.log`](logs/pytest-full.log) · [`logs/coverage-run.log`](logs/coverage-run.log) | 直接 `pytest tests -q -p no:cacheprovider` 为 **73 passed, 35 subtests passed in 39.47s**。为覆盖率复跑同样 73/35 通过，耗时 39.01 s；coverage 总耗时 41.453 s，含启动与检查。 |
| 覆盖率 | [`logs/coverage-report.txt`](logs/coverage-report.txt) | TOTAL 2893 statements、406 missed、732 branches、155 partial，**83%**；`--fail-under=80` 退出 0。未覆盖路径和模块明细保留于报告。 |
| Ruff | [`logs/ruff.log`](logs/ruff.log) | `All checks passed!` |
| 契约 | [`logs/contract-validation.log`](logs/contract-validation.log) | `operations=29 app_writes=10 schemas=61 refs=226`；轻量结构、RBAC、信任边界检查 `OK`。不是红队或形式化证明。 |

## 3. 真实 HTTP 与无头浏览器

| 原始文件 | 内容与最终结果 |
|---|---|
| [`http-e2e.json`](http-e2e.json) · [`logs/http-e2e.log`](logs/http-e2e.log) | `kind=real-http-e2e`, `pass=true`, 开始 `2026-12-27T09:59:20.653254+00:00`, 结束 `2026-12-27T09:59:27.524009+00:00`, **elapsed_seconds=6.871**。`HTTP_E2E_OK elapsed=6.871s`。两个独立 uvicorn 均真实就绪；四角色登录、角色边界 403、参数集真实切换与回滚（回 rev 4）、预报员不具签发权、chief 退回不产生产品、chief 签发不可变产品、回放 40 点/指标一致、缺失值质控告警由 inspector 确认且 admin 403、监控 3/3 成功/avg 115.091 ms/rolling DC 0.9997330895、审计链、通知 7 delivered / 0 failed / 0 pending 且 7 行 JSONL 实读通过。 |
| [`ui-e2e.json`](ui-e2e.json) · [`logs/ui-e2e.log`](logs/ui-e2e.log) | `kind=edge-headless-cdp-ui-e2e`, `pass=true`；开始 `2026-12-27T10:05:49.078Z`，结束 `2026-12-27T10:06:07.838Z`，约 18.760 s。**checks=42 全 ok；consoleErrors/runtimeExceptions/badResponses/failedRequests 均为空；badResponsesNotFavicon 为空**。8 次 prompt 输入被处理并留痕，不是未处理对话框。流程覆盖：管理员方案 draft/rev1、激活切换、回滚到 rev4；预报员查看 active 方案、选择 event1、异步起报成功、详情 7 项指标、原生 SVG 过程线、逐时段 40 行表、YAML/快照哈希/请求审计展示、CSV 导出入口；chief 退回、不可再签发；inspector 确认 P1 缺失告警、原观测不改写；重新起报、签发不可变产品、快照回放新 draft、签发更正产品且首版内容/哈希不变；管理员监控与审计回读（15 条审计、10 个动作，含更正动作）；期间未出现 JS 异常或控制台 error。 |
| [`logs/access.jsonl`](logs/access.jsonl) · [`logs/access-ui.jsonl`](logs/access-ui.jsonl) | HTTP/UI 两轮真实回环访问日志，分别 75 / 139 行；不把它们直接等同于同一口径的请求数。 |
| [`logs/model-calls.jsonl`](logs/model-calls.jsonl) · [`logs/model-calls-ui.jsonl`](logs/model-calls-ui.jsonl) | HTTP/UI 两轮对独立模型服务的真实调用记录，各 3 行；与启动作业、回放、重算等异步流程对应。 |
| [`logs/notifications-http.jsonl`](logs/notifications-http.jsonl) · [`logs/notifications-ui.jsonl`](logs/notifications-ui.jsonl) | HTTP/UI 实际写出的通知投递 JSONL，7 / 12 行。投递健康 `delivered=7,pending=0,failed=0`；仅本地通知链路，不是外部 webhook 送达验收。 |

### 3.1 最终截图（9 张）

截图来自原生双进程 + 无头 Edge 实测，未用效果图或历史截图替代。根报告第 7.2 节实际采用其中的最终实测图，并保留如实说明。

| 截图 | 展示内容 |
|---|---|
| [`ui-schemes.png`](ui-schemes.png) | 管理员参数方案列表、激活/回滚操作与留痕提示 |
| [`ui-forecast-detail.png`](ui-forecast-detail.png) | 预报详情指标卡、过程线与逐时段表 |
| [`ui-forecast-detail-top.png`](ui-forecast-detail-top.png) | 详情页首屏、任务状态与操作区 |
| [`ui-alerts-acknowledged.png`](ui-alerts-acknowledged.png) | 质控告警列表，P1 缺失告警确认后的状态/说明 |
| [`ui-product-issued.png`](ui-product-issued.png) | 值班长签发后的不可变产品视图与哈希 |
| [`ui-replay-draft.png`](ui-replay-draft.png) | 快照回放生成的新预报草稿与来源关系 |
| [`ui-product-corrected.png`](ui-product-corrected.png) | 更正签发的新产品、原产品及追溯关系 |
| [`ui-monitoring.png`](ui-monitoring.png) | 管理员监控：任务成功/耗时/滚动 DC 与通知健康 |
| [`ui-audit.png`](ui-audit.png) | 管理员审计筛选、动作链、理由/操作者与哈希链字段 |

## 4. 最终报告 v2.0 成稿与核验

最终工作包对 `tools/build_report.py` 的两处旧口径做了定点纠错：不再把 CI 配置写成 Linux/Python 3.12 或暗示其已运行，统一为 Python 3.14 的仓库配置并明示仅本地实测；CI 工作流相应改为检查最终 v2.0 页码映射。随后重生成 DOCX，在本机 Word 中导出 PDF，再以独立 `pypdf` 提取检查，不以生成器自报页码替代实际核对。

| 项目 | 最终值 |
|---|---|
| 最终报告 PDF | `report/青河流域洪水预报系统（二期）总结报告_v2.0.pdf`（归档于 Git 历史 `f1b5b23`），2856433 bytes，SHA-256 `A6DA66212FD6D66A50B304CAE687A40FAEC9FA63116604D94B3257A657F5659A` |
| 最终报告 DOCX | `report/青河流域洪水预报系统（二期）总结报告_v2.0.docx`（归档于 Git 历史 `f1b5b23`），2699463 bytes，SHA-256 `C8F9D4DDAE2B3683027AF8C99309460A35A6C41ABEE7C2818F245C49A27D0F15` |
| 渲染路线 | 本机 Microsoft Word 16.0.14334.21116，由定稿 DOCX 经 COM `SaveAs2` 导出为 PDF；`SaveAs2` 立即返回但文件稍后落盘，已等待并以实际文件为准。早期 LibreOffice 路径在本机不稳定，未用于最终件。 |
| 页码映射 | `report/build/v20-pages-actual.json`（归档于 Git 历史 `f1b5b23`）：实际 PDF 中摘要、前言、8 章与各级标题、参考文献共 47 项的 PDF 页索引。 |
| 独立核验 | [`logs/report-check.log`](logs/report-check.log)，`tools/check_report.py --expect report/build/v20-pages-actual.json`：PDF 53 页；`TOC_PAGE_MAP_OK: 47/47`；`TEXT_QUALITY_ANCHORS_OK: 68 anchors; pages with extracted text=53/53`；退出 0。 |
| 报告内容 | v2.0 摘要、第 1–8 章与参考文献全文；统稿更新最终交付范围、已验证数字、缺陷/协作闭环、不足与路线、截图和结论；摘要不夸大最终增量。正文中静态工作包叙述、图注、文档参考与根 README、测试报告、RUNBOOK、SRS 附录 B 一致。 |

报告 DOCX/PDF 在最终校验后不再改写；Git 标签和备份指向该冻结态。报告构建中产生的旧猜测稿/中间渲染已清理，当时仅保留最终实际页码映射用于复现与 CI。原始应用、模型、测试库源码在 12/30 最终复跑后未发生功能性修改；本日改动是报告构建器、CI 配置、文档、证物索引与冻结版本记录。后续主线和报告继续演进为 v2.1、v2.2；当前树只保留 v2.2 的交付件与生成、核验工具，v2.0 冻结件可在上述 Git 历史提交取回。

## 5. 本目录其它文件及复跑说明

- [`environment.txt`](environment.txt)：实际主机、Python/包版本、浏览器/Word、最终验收路线和不做事项。机器时间见上，工作包标签为 12/30。
- [`../../docs/测试报告.md`](../../docs/测试报告.md)、[`../../docs/RUNBOOK.md`](../../docs/RUNBOOK.md)、[`../../README.md`](../../README.md)：最终口径的易读说明和操作/复核入口。
- 本地备份与哈希见工作区外本地文件 `..\backup\2026-12-30\SHA256SUMS.txt`（不随仓库发布）；备份清单与工作区副本分离校验，Git bundle 解包后核对标签和文件。备份是可读离线副本，不等于已完成灾备恢复演练。

复跑入口是根 README 第 3 节。当时报告核验命令为 `python -X utf8 tools/check_report.py`，该旧工具已归档于 Git 历史 `f1b5b23`；当前树的报告核验使用 `python -X utf8 tools/check_report_v22.py`。复跑会改写临时数据库/端口与当前日志，原始最终证据请以本目录现有冻结文件为准，不覆盖原件。

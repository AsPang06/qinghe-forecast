# 2026-12-29 证据索引 · 水量平衡、可观测性、预报重试与 v1.0 成稿

本目录随第 29 号最终质量收口工作包交付，原始运行记录保持原样。`date=2026-12-29` 是任务/工作包标识；机器时钟实际为 **2026-12-27（Asia/Shanghai）**：HTTP 运行于 `2026-12-27T08:37:15Z–08:37:24Z`（本地约 16:37），UI 运行于 `2026-12-27T08:58:27Z–08:58:45Z`（本地约 16:58），环境快照 `2026-12-27T09:15:58Z`，报告与文档在随后本地时间完成。没有为对齐目录名改写原始 JSON 的 `date/started_at/finished_at`。

## 先看结论与验证边界

- **最终门禁（本机实际运行）：** pytest **73 passed、35 subtests passed、34.72 s、0 skipped/failed**；`src/` 分支覆盖 **83%**（2,893 statements / 406 missed，732 branches / 155 partial）；Ruff **All checks passed!**；四场冻结回归 **4/4 PASS**；OpenAPI 轻量契约 **PASS**；真实双进程 HTTP **pass=true，8.579 s**；真实无头 Edge **pass=true，42/42 checks、9 张截图**；报告 v1.0 **49 页、目录 41/41、锚点 62、逐页可提取文本 49/49**。
- **实际运行：** Windows 11（10.0.26300）+ Python 3.14.8 原生两个独立 uvicorn 回环进程 + Microsoft Edge 159 无头 CDP；报告用 python-docx 生成、LibreOffice 26.8.2.2 无头转 PDF、pypdf 独立核验。版本与执行细节见 [`environment.txt`](environment.txt)。
- **验收范围：** 原生双进程 + 无头 Edge 是真实集成验收；不是生产容量/压力、跨浏览器、安全渗透、高可用或真实第三方 webhook 验收。**12/29 未重跑 Docker**；容器既有构建/健康/Compose HTTP 证据在 [`../2026-12-26`](../2026-12-26/README.md)，是较早基线，不冒称最终增量的容器复验。未触发远端 GitHub Actions；`.github/workflows/ci.yml` 已更新最终门禁但只有配置与本地复现，无远端通过结论。未做备份恢复演练，仅 RUNBOOK 给出建议流程。
- **原始性：** 文本 UTF-8；JSON/JSONL/PNG 为脚本原样输出，日志未手工修改通过/失败内容。`date=2026-12-29` 等目录标识与实际机器时间不同已如上说明。摘要数字以原始文件为准，报告与 README 仅做显示舍入。

## 文件清单

| 文件 | 证据内容 | 结果摘要 |
|---|---|---|
| [`environment.txt`](environment.txt) | 本机 OS、Python/依赖、Node/Edge/LibreOffice、硬件与路线说明 | Windows 11、Python 3.14.8、pytest 9.2.0、coverage 7.18.1、ruff 0.17.8、pypdf 6.21.4、python-docx 1.2.0、pandas 3.1.2；原生路线；Docker 未在最终增量重跑 |
| [`logs/pytest-full.log`](logs/pytest-full.log) | `python -X utf8 -m pytest tests -q -p no:cacheprovider` | **73 passed, 35 subtests passed in 34.72s**；无 skip/failure/error |
| [`logs/coverage-report.txt`](logs/coverage-report.txt) | `coverage run --branch --source=src -m pytest …` 后 `coverage report -m` | **TOTAL 83%**；各源文件细分、缺失行/分支见原文 |
| [`logs/ruff.log`](logs/ruff.log) | `python -X utf8 -m ruff check .`（最终源码+工具） | **All checks passed!** |
| [`logs/regression.log`](logs/regression.log) / [`logs/regression.json`](logs/regression.json) | `python -X utf8 tests/regression.py --json …` | 四场 PASS；DC 下降 +4.959e-06、−4.761e-07、+1.478e-05、−4.490e-06，均远小于 0.01；参考 DC/冻结数据未改 |
| [`logs/contract-validation.log`](logs/contract-validation.log) | `python -X utf8 tools/validate_contract.py` | operations 29、app_writes 10、schemas 61、refs 226；RBAC/信任边界轻量通过，非渗透测试 |
| [`http-e2e.json`](http-e2e.json) / [`logs/http-e2e.log`](logs/http-e2e.log) | `python -X utf8 scripts/smoke_day28.py --result-json …`，原生双 uvicorn 真实回环 HTTP | **pass=true，8.579 s**；3/3 预报成功、平均 141.069 ms、滚动 DC≈0.9997331；10 类预期审计动作可查；通知 7 delivered/0 pending/0 failed；403 角色边界实测 |
| [`ui-e2e.json`](ui-e2e.json) / [`logs/ui-e2e.log`](logs/ui-e2e.log) | `node scripts/ui_smoke_day28.mjs`，真实无头 Edge/CDP | **pass=true，42/42 checks，9 截图**；JS 未捕获异常/console error/失败资源请求/预期外 4xx/5xx 为空 |
| [`ui-*.png`](ui-monitoring.png)（9 张） | 实际页面截图，见下 | 管理员监控/审计、方案、退回、过程线、告警、首版/更正产品、回放新草案 |
| [`logs/access.jsonl`](logs/access.jsonl) / [`logs/access-ui.jsonl`](logs/access-ui.jsonl) | API 真实运行产生的访问 JSONL（HTTP 冒烟 / UI 运行） | 每请求含 `request_id/method/path/status/duration_ms`；不含查询串、请求体、认证头或口令等敏感原文 |
| [`logs/model-calls.jsonl`](logs/model-calls.jsonl) / [`logs/model-calls-ui.jsonl`](logs/model-calls-ui.jsonl) | 模型调用 JSONL（两次独立运行） | 以 `forecast_id/attempt/model_request_id/outcome/duration_ms` 关联实际模型调用 |
| [`logs/notifications-http.jsonl`](logs/notifications-http.jsonl) | HTTP 黄金路径的本地通知投递日志 | 7 行：2 条产品签发（首版+更正）+5 条质控告警；0 pending/failed |
| [`logs/report-check.log`](logs/report-check.log) | `python -X utf8 tools/check_report.py --expect report/build/v10-pages-verified.json` | `TOC_PAGE_MAP_OK: 41/41 entries match PDF`；`TEXT_QUALITY_ANCHORS_OK: 62 anchors; pages with extracted text=49/49`；exit 0 |
| [`logs/docs-ci-check.log`](logs/docs-ci-check.log) | 文档本地链接与 CI YAML 静态解析（本地、非远端运行） | 检查 6 份交付文档的 120 条本地链接，0 失效；`ci.yml` YAML 可解析、job/steps/Python 3.14 配置读取正常；不表示 GitHub Actions 已实际执行 |

### 截图对应关系

| 截图 | 页面事实 |
|---|---|
| [`ui-schemes.png`](ui-schemes.png) | 管理员方案治理：冻结参数集、激活/停用/修订入口与历史 |
| [`ui-forecast-detail.png`](ui-forecast-detail.png) | 被 chief 退回的成功预报：`returned`，不提供签发、页面明确请重新起报、只读保留 |
| [`ui-forecast-detail-top.png`](ui-forecast-detail-top.png) | 详情顶部过程线：40 个过程点、指标与实测/模拟曲线 |
| [`ui-alerts-acknowledged.png`](ui-alerts-acknowledged.png) | 巡检员确认缺测告警后的操作者/时间/说明留痕，原始观测不改写 |
| [`ui-product-issued.png`](ui-product-issued.png) | chief 签发首版产品：只读、不可变 SHA-256、意见、角色与时间 |
| [`ui-replay-draft.png`](ui-replay-draft.png) | 对已签发源预报回放产生的新成功草稿；回放不自动成为正式产品/更正 |
| [`ui-product-corrected.png`](ui-product-corrected.png) | chief 对回放草稿签发更正：新不可变产品指向原产品，原产品/哈希保留 |
| [`ui-monitoring.png`](ui-monitoring.png) | 管理员日常监控/通知健康；到达率无分母显示 `—` |
| [`ui-audit.png`](ui-audit.png) | 管理员全链审计筛选：15 条、覆盖签发/更正/回放/告警确认等 |

UI 运行实际监控显示：业务日 2026-12-27、3/3 成功、缺测 0、到达率无观察分母 `—`、通知送达 7。UI 与 HTTP 是两次独立运行，端口、标识、任务/产品 ID 与耗时不同，不能混作同一次运行。原始 UI JSON 还记录真实对话框提示、交互滚动位置与页面文本明细，用于证明页面状态而非伪造 API 字段。

## 模型与工程增量对应证据

- **RIM 守恒修复：** `src/xaj/model.py` 蓄水式减去 `RIM`；`tests/test_water_balance.py` 9 项覆盖四场闭合、超容初值归一化、全零/干旱/暴雨及不透水径流不造水；`tests/test_regression_gate.py` 4 项与 `tests/regression.py` 实测四场。重算并刷新 `data/golden/baseline.json`、`manifest.json` 的源码指纹，未改冻结数据/参数/参考指标。
- **可观测与重试：** `tests/test_day29.py` 5 项验证请求 JSONL 关联与敏感信息省略、`/health` 运行与 HTTP 快照、两次瞬态失败退避后成功、不可重试不重试、预算耗尽后失败且人工重放恢复。实际运行的 `logs/access*.jsonl`、`logs/model-calls*.jsonl` 为原生 HTTP/UI 冒烟产生；重试专项主要由隔离自动化测试覆盖，不能把本次黄金路径冒称发生了真实故障注入。
- **报告与文档：** 最终报告位于 `report/青河流域洪水预报系统（二期）总结报告_v1.0.docx`（2,694,954 bytes）与同名 `.pdf`（5,112,909 bytes，49 页）；当时使用的页码映射 `report/build/v10-pages-verified.json` 未随仓库跟踪（保留的历史文件名，不是当前可点击入口）。过程数量与脚本细节见 [`docs/测试报告.md`](../../docs/测试报告.md)、[`docs/RUNBOOK.md`](../../docs/RUNBOOK.md)、[`docs/adr/0005-observability-retry-and-quality-gates.md`](../../docs/adr/0005-observability-retry-and-quality-gates.md)。

## 复现命令

在本仓库 `qinghe-forecast` 根（正常环境先安装 `requirements-dev.txt`，并设 `PYTHONUTF8=1`；原生工具如用 `src` 布局需 `PYTHONPATH=src`）：

```powershell
python -X utf8 tests\regression.py
python -X utf8 -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage report -m --fail-under=80
python -X utf8 -m ruff check .
python -X utf8 tools\validate_contract.py
python -X utf8 scripts\smoke_day28.py --result-json _evidence\2026-12-29\http-e2e.json
node scripts\ui_smoke_day28.mjs
python -X utf8 tools\check_report.py --expect report\build\v10-pages-verified.json
```

重跑会刷新一次性回环数据、截图、请求 ID、时间、日志与报告构建产物；保留当前交付记录用于追溯。本机平台的测试工具安装与临时目录 ACL 处理只是执行细节（见 `environment.txt`），不要求普通环境照搬探针路径。最终原始文件不因复现命令而重写为“示例输出”。历史 12/26–12/28 目录仍保留当时证据与报告版本说明，不把历史值当成本次最终门禁。

> 上述代码块是 12/29 当时执行的原始命令记录，其中 `report\build\v10-pages-verified.json` 未随仓库跟踪，不能按该历史命令直接复跑报告核验；当前可复跑的报告核验入口见根 [README 第 3 节](../../README.md#3-复现与增量复核)及 [v2.0 最终阶段证据](../2026-12-30/README.md)。

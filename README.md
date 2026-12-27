# 青河流域洪水预报系统（二期）

> **2026-12-30 最终交付工作包｜全文统稿、最终复跑、报告 v2.0 成稿、发布冻结与本地备份**
>
> 在 12/29 质量收口基础上，本工作包完成总结报告全文复读和统稿，刷新摘要、第 8 章与参考文献，统一正文、图注、SRS、测试报告和运维手册的交付口径；随后复跑冻结代码的本地质量门禁、真实 HTTP 黄金路径和无头 Edge 浏览器验收，并修复报告生成器及 CI 中残留的旧环境口径。最终报告 **v2.0** 为 53 页，目录 47/47 与 PDF 实际页码一致，68 组文本锚点通过，53/53 页可抽取文本；报告和代码以本地标签 **`v2.0-final`** 冻结。最终交付以本页、[报告 v2.0](report/青河流域洪水预报系统（二期）总结报告_v2.0.pdf)、[测试与验收报告](docs/测试报告.md) 和 [`_evidence/2026-12-30`](_evidence/2026-12-30/README.md) 为准；历史目录保留各自阶段快照。

**验证边界。** 2026-12-30 的实测是 **Windows 11、Python 3.14.8、两个本机 uvicorn 进程、真实回环 HTTP、真实无头 Microsoft Edge**：`pytest` **73 passed / 35 subtests passed**；分支覆盖率 **83%**（阈值 80%）；Ruff PASS；冻结回归 **4/4 PASS**；轻量契约 PASS；HTTP 黄金路径 PASS（**6.871 s**）；浏览器 **42/42**、**9 张截图**，实耗约 **18.8 s**。最终报告在本机 Microsoft Word 中渲染成 PDF。**未在最终版本上重跑 Docker Compose，未重新驱动远端 CI，也未执行新的备份恢复或重建演练**；这些不计作 12/30 已实测。本机无生产容量、灾难恢复、渗透或外部 webhook 送达的验收结论。

## 1. 最终交付物

| 交付物 | 最终状态（2026-12-30） | 入口与证据 |
|---|---|---|
| 可运行纵切 | FastAPI 两个独立进程（app 与 model-service）；启用真实模型服务，非静默 fallback。场景、参数治理、起报、模型作业、回放、签发、更正与撤回、质控告警、监控和审计沿 HTTP 联通。 | [源服务](src/)；[最终 HTTP 黄金路径](_evidence/2026-12-30/http-e2e.json)、[最终 UI](_evidence/2026-12-30/ui-e2e.json) |
| 水文数值内核 | 新安江模型二期修复；冻结参数集 `calib-2023A`，4 场黄金事件全部通过回归阈值。 | [最终回归 JSON](_evidence/2026-12-30/logs/regression.json)；第 6 章 |
| 总报告 | **《青河流域洪水预报系统（二期）总结报告》v2.0**：摘要、8 章、参考文献；53 页；目录及书签检查、全页文本抽取检查通过。 | [PDF](report/青河流域洪水预报系统（二期）总结报告_v2.0.pdf) · [DOCX](report/青河流域洪水预报系统（二期）总结报告_v2.0.docx) · [核验日志](_evidence/2026-12-30/logs/report-check.log) |
| 工程文档 | [软件需求规格说明 QH-SRS-001](docs/SRS.md)（v0.1 冻结需求正文 + 12/29 附录 A + 12/30 最终回注附录 B）、[测试与验收报告 v2.0](docs/测试报告.md)、[运维与交付手册 v2.0](docs/RUNBOOK.md)、本 README。 | [`docs/`](docs/) |
| 代码与部署 | 本地 Git 发布标签 `v2.0-final`；仓库 `.github`、Docker/compose 基线保留。最终验收采用原生双进程；既有容器证据保持历史口径。 | `git tag -n9 v2.0-final`；[CI](.github/workflows/ci.yml)；[compose](compose.yaml)、[Dockerfile](Dockerfile) |
| 本地备份 | 工作区外 `..\backup\2026-12-30`：完整 Git bundle、报告 DOCX/PDF 副本和校验清单；备份内容独立复核。 | [`backup/2026-12-30/SHA256SUMS.txt`](../backup/2026-12-30/SHA256SUMS.txt) |

## 2. 最终验证结果

`date=2026-12-30` 是工作包标识；证据内 `recorded_at`、`started_at` 等来自本机实际 UTC 时钟并原样保留，不为对齐目录名回写时间。最终结果目录：[`_evidence/2026-12-30`](_evidence/2026-12-30/README.md)。退出码与耗时见 [`gate-exit-codes.json`](_evidence/2026-12-30/logs/gate-exit-codes.json)。

| 检查 | 最终命令/对象 | 最终实测 | 原始记录 |
|---|---|---|---|
| 冻结回归 | `python -X utf8 tests/regression.py --json …` | 4/4 PASS；逐场 DC 降幅远小于 0.01 | [regression.log](_evidence/2026-12-30/logs/regression.log) |
| 单元/集成/契约 | `python -X utf8 -m pytest tests -q -p no:cacheprovider` | **73 passed, 35 subtests passed in 39.47 s**，无 skip | [pytest-full.log](_evidence/2026-12-30/logs/pytest-full.log) |
| 分支覆盖率 | `coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider`；`coverage report -m --fail-under=80` | **83%**（2893 statements / 406 missed / 732 branches / 155 partial）；退出 0 | [coverage-report.txt](_evidence/2026-12-30/logs/coverage-report.txt) |
| 静态检查 | `python -X utf8 -m ruff check .` | `All checks passed!` | [ruff.log](_evidence/2026-12-30/logs/ruff.log) |
| 轻量契约 | `python -X utf8 tools/validate_contract.py` | PASS；29 operations / 10 app_writes / 61 schemas / 226 refs | [contract-validation.log](_evidence/2026-12-30/logs/contract-validation.log) |
| 真实 HTTP 黄金路径 | `python -X utf8 scripts/smoke_day28.py --result-json …`；两个独立 uvicorn、临时端口与数据库 | **HTTP_E2E_OK elapsed=6.871 s**；真实回环请求覆盖 RBAC、参数切换/回滚、预报签发/更正链、回放 40 点、质控确认、监控、审计、通知落盘 | [http-e2e.json](_evidence/2026-12-30/http-e2e.json)、[http-e2e.log](_evidence/2026-12-30/logs/http-e2e.log) |
| 真实浏览器验收 | 原生双进程 + 固定无头 Edge（CDP）；`node scripts/ui_smoke_day28.mjs` | PASS；**42/42 项**，**9 张截图**，约 **18.8 s**；控制台异常、失败请求等为 0，关键操作与回读通过 | [ui-e2e.json](_evidence/2026-12-30/ui-e2e.json)、[截图索引](_evidence/2026-12-30/README.md) |
| 报告成稿 | Word 渲染 PDF 后 `tools/check_report.py --expect report/build/v20-pages-actual.json` | **53 页；TOC 47/47 匹配实际 PDF；68 锚点；正文可抽取 53/53 页** | [report-check.log](_evidence/2026-12-30/logs/report-check.log)、[实际页码映射](report/build/v20-pages-actual.json) |

环境与版本见 [`_evidence/2026-12-30/environment.txt`](_evidence/2026-12-30/environment.txt)。本工作区使用 Python 3.14.8；为运行测试依赖，本轮将已安装的 `pytest / coverage / httpx / pandas / ruff / pypdf` 等放入工作区 `_probe/pylibs`，通过 `PYTHONPATH` 引入，未把它们混入运行时依赖。生产运行依赖仍以 [`requirements.lock`](requirements.lock) 与 [`requirements.txt`](requirements.txt) 为准。

### 2.1 模型回归

| 事件 | 用途 | DC（当前） | DC（冻结参考） | DC 降幅（参考−当前） | RMSE（m³/s） | 门禁 |
|---|---|---:|---:|---:|---:|---|
| event1 | 率定 1 | 0.99973309 | 0.99973805 | +4.959e-06 | 1.227 | PASS |
| event2 | 率定 2 | 0.99838818 | 0.99838771 | −4.761e-07 | 9.158 | PASS |
| event3 | 率定 3 | 0.99971539 | 0.99973017 | +1.478e-05 | 3.094 | PASS |
| event4 | 检验 | 0.99906088 | 0.99905639 | −4.490e-06 | 3.488 | PASS |

门禁是不允许任一场的 DC 下降超过 0.01。以上是冻结资料的回归，不代表新流域、无资料地区或生产预报精度保证。

### 2.2 历史容器证据边界

[`_evidence/2026-12-26`](_evidence/2026-12-26/README.md) 第 5 节及 [`2026-12-28`](_evidence/2026-12-28/README.md) 记录了当时 Windows 11 + Docker Desktop（WSL2）实际构建并启动 Compose、两服务 healthy 及 Compose HTTP 黄金路径通过；容器路线未驱动无头 Edge。后续代码、文档和最终报告已继续变更，因此该证据只证明当时容器化路线可运行，**不代替 12/30 最终版本的原生双进程与 Edge 实测，也不宣称最终容器镜像已重验**。

## 3. 复现与增量复核

以下命令在本机实际通过；在普通环境可去掉 `_probe/pylibs` 前缀，先安装测试依赖。脚本采用工作区/临时 SQLite 或临时端口；重跑会改写指定的输出或截图，追溯原始最终结果请读取 `_evidence/2026-12-30`，不要覆盖原始证据。

```powershell
$env:PYTHONPATH = 'D:\新安江模型\_probe\pylibs;D:\新安江模型\qinghe-forecast\src'
$py = 'C:\Users\33917\AppData\Local\Python\pythoncore-3.14-64\python.exe'
& $py -X utf8 tests/regression.py
& $py -X utf8 -m pytest tests -q -p no:cacheprovider
& $py -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
& $py -X utf8 -m coverage report -m --fail-under=80
& $py -X utf8 -m ruff check .
& $py -X utf8 tools/validate_contract.py
& $py -X utf8 tools/check_report.py
```

报告是本仓库的正式 Word 可编辑稿与交付 PDF。若需从数据重建，`tools/build_report.py --pages report/build/v20-pages-actual.json` 生成同页码口径的 DOCX，随后在本机 Microsoft Word 中导出/另存 PDF（Word COM `SaveAs2` 返回后仍须等待实际落盘）；再运行 `check_report.py`。最终定稿 PDF 的生成及检查日志已留存，重建会改变时间戳和哈希，不应冒充冻结件。

真实服务黄金路径另见 [`scripts/smoke_day28.py`](scripts/smoke_day28.py) 与 [`scripts/ui_smoke_day28.mjs`](scripts/ui_smoke_day28.mjs)（另有较早的 stage-26 冒烟 [`smoke_http.py`](scripts/smoke_http.py)，不是 12/30 最终黄金路径证据的生产脚本）；UI 脚本默认输出到 `_evidence/2026-12-28`，复跑时用本轮 `QINGHE_EVIDENCE_DIR` 与 `QINGHE_UI_WORK_DIR` 指到独立目录，固定使用本机 Edge 路径，在别的机器需改浏览器路径。运维检查、参数快照、导出与备份恢复步骤见 [RUNBOOK](docs/RUNBOOK.md)。部署定义保留于 [`compose.yaml`](compose.yaml) 与 [`Dockerfile`](Dockerfile)；它们是历史容器路线的可复现定义，最终镜像构建/启动不属于本次已重跑门禁。

## 4. 仓库导航与发布基线

```text
qinghe-forecast/
  README.md                         本页：最终交付状态与复核入口
  docs/                             需求规格（含附录 A/B）、测试与验收报告、RUNBOOK
  report/                           总结报告 v2.0 DOCX/PDF；report/build/ 页码映射等渲染证据
  src/xaj/                          新安江内核、数据验证与模型服务
  src/forecast_app/                 应用 API、RBAC、领域服务、存储与工作台静态资源
  contracts/                        OpenAPI 与前端契约
  tests/                            单元、集成、契约、回归
  scripts/                          HTTP / 无头 Edge 端到端取证
  tools/                            契约、报告构建与检查
  _evidence/                        历史与最终运行证据（只追加，不改写历史）
  backups/                          仓库内示例/脚本；真实本地备份在 ../backup/2026-12-30
```

- **唯一最终运行证据：** [`_evidence/2026-12-30`](_evidence/2026-12-30/README.md)。`2026-12-26`～`2026-12-29` 及其它更早目录只作阶段证据；旧报告 v0.x/v1.0、旧 SRS 正文与旧日志不追溯改写。
- **最终发布件：** 本地标签 `v2.0-final` 指向包含代码、SRS、报告 DOCX/PDF、证据索引和备份说明的最终提交；所有校验和及独立复核见本地[备份清单](../backup/2026-12-30/SHA256SUMS.txt)。无远端仓库、无远端 CI 运行或签署声明。
- **未完成事项：** 真实生产部署、容量/长稳/多浏览器与安全测试、外部通知实际 webhook 通道、自动备份恢复和故障演练、最终镜像重验、Redocly 远端运行等仍在报告第 7 章列为后续；未知不等于已通过。

# 青河流域洪水预报系统（二期）

> 本页按**系统组成**与**交付阶段**梳理二期成果：先说明系统各部分分别负责什么，再说明每个阶段做了什么、留下了什么证据。历史证据目录与原始日志保留其原始时间戳，正文只使用阶段称谓；最终验证结果单独集中列出，避免把较早阶段的数据误读为最终状态。

> **当前同步报告 v2.2（课件对齐定稿版）：** [总结报告](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)已按当前工作树重编并输出 DOCX/PDF，对照课程第四讲第 43–47 页逐项说明大作业二期的必做 M1–M5、选做 O1–O4 与交付物边界。正文不再写具体日历时间或钟点，而按版本、当前实现、归档证据与未验收项区分口径。此前 v2.1、v2.0 及 `v2.0-final` 标签的历史证据保留在 Git 历史中，不再充当当前交付说明；当前树只分发现行 v2.2 报告与其生成、核验工具。

> **验证边界：** v2.0 最终验收在本机 Windows 11、Python 3.14.8、两个独立 uvicorn 与真实回环 HTTP、无头 Microsoft Edge 上完成。实测：pytest 73 passed、35 subtests passed；分支覆盖率 83%（阈值 80%）；Ruff PASS；冻结回归 4/4 PASS；轻量契约 PASS；HTTP 黄金路径 PASS（6.871 s）；浏览器 42/42、9 张截图（约 18.8 s）；报告经本机 Microsoft Word 渲染为 PDF。v2.0 最终验收本身未重跑 Docker Compose、未把远端 CI 纳入最终验收、未执行备份恢复演练；不给出生产容量、灾备、渗透测试或外部 webhook 结论。
>
> **交付后的独立补强（不改写 `v2.0-final` 及 v2.0 报告）：** 本机最终增量在 Docker Desktop 上以本地旧镜像进行**离线**增量构建并启动隔离双服务，`healthy` 后真实回环 HTTP E2E `pass=true`（4.004 s）；仓库原 Dockerfile 的在线全新构建在本机 Windows 未通过（无法连接 Docker Hub），失败记录保留。SQLite 备份恢复/重启演练在本机 `pass=true`（11.457 s）：历史 15 条审计与产品指纹可读，恢复后新增预报/签发/通知，重启后审计 18 条、完整性/外键/链 OK；该隔离演练随后已纳入 CI `verify`。后续 [GitHub Actions run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695)（提交 `0b7340d…`）两作业全成功：独立容器作业在全新 GitHub 托管 Linux runner 在线干净构建，双服务 `healthy` 且真实回环 HTTP E2E `pass=true`（5.884 s）；`verify` 既有质量门禁与隔离恢复演练通过（6.982 s，审计 15→18、通知 8 行）。托管 runner 成功不消除本机联网失败，也不是生产部署验收；仍不声称自动定时备份、异地灾备、高可用、生产容量/安全或外部 webhook 已验收。详见[闭环补强证据](_evidence/post-delivery-hardening/README.md)及[远端 CI 原始归档](_evidence/post-delivery-hardening/remote-ci/README.md)。
>
> **交付后功能增量 v0.2.0（独立于上述 v2.0 冻结报告、标签与证据）：** 在二期冻结代码上补齐了原先仅停留在需求/契约的自动调度（manual 之外的 `daily`、`flood_season`，持久化游标、前序成功约束、失败阻断与终态通知）、定时任务的源场次与前置输入传递，以及值班长对**尚在排队、未被模型认领**预报的初始状态校正（新不可变快照、前后值、版本、原因与审计）。OpenAPI 与 `contract_version` 升至 `0.2.0`，工作台方案登记可选择定时调度、可查看调度游标，预报详情显示当前初态与校正记录，值班长可对排队任务校正。初版本地质量门禁读数见第 2.0 节；原增量提交 `ee757b9` 的 [GitHub Actions run 52124737887](https://github.com/AsPang06/qinghe-forecast/actions/runs/52124737887) 已两作业全成功，其中容器作业覆盖既有的真实 HTTP 黄金路径。该增量阶段**没有**新增针对新表单、初态校正或调度游标的真实浏览器端到端验收，也没有重新生成 Word/PDF 报告或移动 `v2.0-final`；后续依次形成 v2.1 同步稿与当前 v2.2 课件对齐稿。交付后规范化修复统一了健康检查契约版本并加入文档链接/锚点/可移植性检查，详见第 2.0 节及[v0.2.0 增量与复验记录](_evidence/scheduled-forecast-increment/README.md)；规范化提交 `33a8bc5` 的 [run 52126602284](https://github.com/AsPang06/qinghe-forecast/actions/runs/52126602284) 也已两作业全成功。自动调度仍是单机 worker 的本地实现，不等于生产调度平台。
>
> **课件对齐补强与当前 v2.2 验收口径：** 复核第四讲确认必做 M1–M5 为数据入库与质控、预报流水线、结果管理、方案管理、留痕；O1 实时校正、O2 超警自动判别并通知、O3 集合预报未实现，O4 基础工作台已交付。对照发现方案管理缺少可发现的受控删除入口，遂补管理员删除未使用的非活动方案：DELETE 契约、`scheme_deletions` 墓碑、引用保护、幂等/审计、工作台入口与 3 项集成测试，原方案/修订/历史预报不物理删除。当前本机复跑为 **82 passed、43 subtests passed**，语句与分支综合覆盖率 **84%**（3267 statements / 435 missed / 856 branches / 173 partial）；OpenAPI 为 **32 operations / 12 app_writes / 71 schemas / 264 refs**。新增删除、调度与校正控件没有新增真实浏览器端到端验收，本轮也没有重跑一键启动或远端 CI；详细读数和边界见第 2.0.1 节与[当前报告](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)。

## 1. 系统组成与阶段进展

### 1.1 系统组成（不同部分）

| 部分 | 职责与位置 |
|------|------------|
| 水文数值内核 | `src/xaj/`：三水源新安江模型、输入验证和评价指标；二期修正水量平衡，并保持冻结黄金资料的四场回归通过。 |
| 模型服务与应用层 | `src/qinghe/`：独立模型服务、FastAPI 应用、RBAC、场景与参数方案治理、起报与异步预报作业、回放、产品签发/更正/撤回、质控告警、通知、监控审计与 SQLite 存储。 |
| 预报工作台 | `web/index.html`：面向防汛值班的业务工作台，覆盖场景与参数、起报、回放、产品治理、质控与监控。 |
| 契约与配置 | `openapi.yaml` 定义 HTTP 操作与数据结构契约；`configs/` 存放参数与质控配置；`data/golden/` 保存冻结黄金资料与指纹。 |
| 验证与工具 | `tests/` 覆盖单元、集成、契约、回归与水量平衡；`scripts/` 执行真实 HTTP 与无头 Edge 取证；`tools/` 负责契约校验、报告构建与检查。 |
| 文档与报告 | `docs/`：需求规格、领域模型、总体架构、ADR、测试与验收报告、运维与交付手册；`report/`：总结报告 DOCX/PDF 与页码映射等渲染证据。 |
| 交付与运维 | `Dockerfile`、`compose.yaml` 为容器路线的部署定义；`.github/workflows/ci.yml` 为 CI 配置；`_evidence/` 按阶段归档运行证据。 |

### 1.2 分阶段交付路线（不同阶段）

| 阶段 | 主题 | 主要工作与成果 | 阶段证据 |
|------|------|----------------|----------|
| 阶段一 | 设计与契约基线 | 形成需求规格、领域模型、总体架构、四篇 ADR 与 OpenAPI 契约的设计基线；搭建报告草稿骨架；独立静态评审发现更正链契约阻断并推动修订。此时尚无 HTTP 实现。 | [阶段一证据](_evidence/baseline-establishment/README.md) |
| 阶段二 | 模型服务与容器化初验 | 交付独立模型服务、模型异步作业与真实两进程 HTTP 冒烟；冻结四场回归通过。阶段记录还包含 Docker Compose 容器路线实跑验收：镜像构建、两服务 healthy、Compose HTTP 黄金路径通过，未驱动 Edge。 | [阶段二证据](_evidence/model-service-containerization/README.md) |
| 阶段三 | 业务核心纵切 | 场景与参数方案、起报、回放、导出、审计沿 HTTP 与工作台联通；45 项 unittest（5 项因环境跳过）、真实 HTTP 冒烟与无头 Edge 30 项断言通过；报告更新至 v0.3。 | [阶段三证据](_evidence/core-workflow-integration/README.md) |
| 阶段四 | 产品治理与质控闭环 | 预报退回/签发/更正/撤回、质检告警确认、监控日统计与审计、通知落盘接入；部署配置检查通过。unittest 59/59，HTTP 黄金路径 7.267 s，浏览器 42/42、9 张截图。 | [阶段四证据](_evidence/business-control-and-issuance/README.md) |
| 阶段五 | 质量收口与 v1.0 | 修正模型水量平衡与冻结源码指纹；接入可观测性与 JSONL 运行日志；预报失败实现有界退避重试。pytest 73 项与 35 subtests 通过、分支覆盖 83%、Ruff PASS；报告 v1.0 共 49 页。 | [阶段五证据](_evidence/quality-hardening/README.md) |
| 阶段六 | 最终交付与 v2.0 | 全文统稿，统一正文、图注、SRS、测试报告与 RUNBOOK 口径；复跑全部质量门禁、真实 HTTP 黄金路径与无头 Edge 验收；报告经 Microsoft Word 渲染为 53 页 PDF；建立本地发布标签 `v2.0-final` 与工作区外备份。 | [阶段六证据](_evidence/final-delivery/README.md) |
| 交付后补强 | 最终容器、备份恢复与 CI 实跑 | 在 `v2.0-final` 之后先在本机复验最终增量容器（离线增量构建、隔离双服务、真实 HTTP E2E）和单机多库备份恢复/重启；随后将隔离恢复演练加入 CI，并在 GitHub 托管 Linux runner 实测干净联网构建与最终容器 HTTP。本机 Windows 联网失败、无头 Edge 未在 CI 重跑及灾备等残余边界仍保留。 | [闭环补强证据](_evidence/post-delivery-hardening/README.md)、[远端 CI 归档](_evidence/post-delivery-hardening/remote-ci/README.md) |
| v0.2.0 功能增量 | 定时滚动补强与初态校正 | 自动调度配置/游标/runner、终态失败通知、queued 初始状态校正、OpenAPI v0.2.0 与工作台入口；初版本地自动化 79 passed、43 subtests、分支覆盖 84%；原增量提交 `ee757b9` 的远端 CI 两作业成功，规范化修复另加契约版本与文档检查。未新增新 UI 的真实浏览器 E2E；该阶段未重发报告，后续依次形成 v2.1、v2.2 同步稿。 | [增量与交付后复验记录](_evidence/scheduled-forecast-increment/README.md)、[原增量远端 CI](https://github.com/AsPang06/qinghe-forecast/actions/runs/52124737887) |
| 课件对齐补强 v2.2 | 必做基线复核与受控删除 | 按第四讲第 43–47 页对齐交付物、必做 M1–M5 与选做 O1–O4；补方案受控删除、墓碑、引用保护、审计/幂等及工作台入口；当前 82 passed、43 subtests、综合覆盖 84%；同步 README、测试报告与 v2.2 总结报告。 | [v2.2 核验日志](report/build/v22-report-check.log)、[当前报告](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf) |

### 1.3 最终交付物

| 交付物 | 最终状态 | 入口与证据 |
|--------|----------|------------|
| 可运行业务纵切 | FastAPI 为两个独立进程：应用服务 `app` 与独立模型服务 `model-service`；显式启用真实模型服务，不是静默 fallback。场景、参数治理、起报、模型作业、回放、签发、更正撤回、质控告警、监控、审计与通知沿 HTTP 联通。 | [应用代码](src/qinghe/)、[最终阶段 HTTP 黄金路径](_evidence/final-delivery/http-e2e.json)、[最终阶段 UI 验收](_evidence/final-delivery/ui-e2e.json) |
| 水文数值内核 | 二期修复模型水量平衡；在冻结参数集 `calib-2023A` 上，4 场黄金事件全部通过回归门禁，详见第 2.1 节。 | [模型内核](src/xaj/)、[最终阶段回归 JSON](_evidence/final-delivery/logs/regression.json)、[当前同步报告](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)第 2、6 章 |
| 总报告 | **现行同步版**《青河流域洪水预报系统（二期）总结报告》v2.2（课件对齐定稿版）：摘要、8 章、参考文献，PDF 共 36 页（含封面，页脚至第 35 页）；按课件必做 M1–M5 与选做 O1–O4 对照实现和边界，同步受控删除、82 项自动化、当前覆盖率与质量门禁，正文不写具体日期或钟点。v2.1 与 v2.0（53 页）只保留在 Git 历史中，当前树仅分发 v2.2。 | [现行 PDF](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)、[现行 DOCX](report/青河流域洪水预报系统（二期）总结报告_v2.2.docx)、[现行核验日志](report/build/v22-report-check.log)、[页码映射](report/build/v22-pages-actual.json) |
| 工程文档 | [软件需求规格说明（QH-SRS-001）](docs/SRS.md)：v0.1 冻结需求正文，附质量收口回注的附录 A、最终交付附录 B、交付后闭环补强附录 C、功能增量附录 D，以及 v2.2 课件对齐与受控删除附录 E；[测试与验收报告](docs/测试报告.md)、[运维与交付手册](docs/RUNBOOK.md) 的历史读数保留，并在文末追加当前 v2.2 口径。 | [docs/](docs/)、[当前报告](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf) |
| 代码与部署 | 本地 Git 发布标签 `v2.0-final` 指向最终交付提交且未移动；GitHub 仓库的 CI 现含 `verify`（质量门禁与隔离恢复演练）和 `container-build-and-http`（托管 runner 干净构建、Compose 健康与真实 HTTP）。v2.0 最终验收仍采用本机原生双进程，后续结果单列。 | [CI 配置](.github/workflows/ci.yml)、[compose.yaml](compose.yaml)、[Dockerfile](Dockerfile)、[远端 CI 实测](_evidence/post-delivery-hardening/remote-ci/README.md)、[最终阶段证据](_evidence/final-delivery/README.md) |
| 本地备份 | 工作区外本地备份目录保存完整 Git bundle、报告 DOCX/PDF 副本与 SHA-256 校验清单，可独立复核。备份是本地资产，不随 GitHub 仓库发布。 | 备份校验清单（SHA-256）见工作区外本地备份目录 |

## 2. 最终验证结果

以下为最终交付阶段的最后一次实测，不把更早阶段的通过记录当作最终版本的结果。证据中的 `recorded_at` / `started_at` 等字段和原始日志由脚本原样保留，本页正文不展开具体日期。完整索引见[最终阶段证据](_evidence/final-delivery/README.md)，门禁退出码见[gate-exit-codes.json](_evidence/final-delivery/logs/gate-exit-codes.json)。

| 检查 | 最终命令 / 对象 | 最终实测 | 原始记录 |
|------|----------------|----------|----------|
| 冻结回归 | `python -X utf8 tests/regression.py --json …` | **4 / 4 PASS**；逐场 DC 降幅远小于 0.01 | [regression.log](_evidence/final-delivery/logs/regression.log) |
| 单元 / 集成 / 契约 | `python -X utf8 -m pytest tests -q -p no:cacheprovider` | **73 passed, 35 subtests passed in 39.47 s**，无 skip | [pytest-full.log](_evidence/final-delivery/logs/pytest-full.log) |
| 分支覆盖率 | `coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider`；`coverage report -m --fail-under=80` | **83%**（2893 statements / 406 missed / 732 branches / 155 partial）；exit 0 | [coverage-report.txt](_evidence/final-delivery/logs/coverage-report.txt) |
| 静态检查 | `python -X utf8 -m ruff check .` | `All checks passed!` | [ruff.log](_evidence/final-delivery/logs/ruff.log) |
| 轻量契约 | `python -X utf8 tools/validate_contract.py` | **PASS**；29 operations / 10 app_writes / 61 schemas / 226 refs | [contract-validation.log](_evidence/final-delivery/logs/contract-validation.log) |
| 真实 HTTP 黄金路径 | 真实 HTTP 黄金路径脚本；两个独立 uvicorn、临时端口与临时数据库 | **HTTP_E2E_OK elapsed=6.871 s**；覆盖 RBAC、参数切换与回滚、预报签发与更正链、回放 40 点、质控确认、监控、审计、通知落盘 | [http-e2e.json](_evidence/final-delivery/http-e2e.json)、[http-e2e.log](_evidence/final-delivery/logs/http-e2e.log) |
| 真实浏览器验收 | 原生双进程 + 固定无头 Edge（CDP）；无头 Edge 验收脚本 | **PASS**；42 / 42 断言，9 张截图，约 18.8 s；console 异常 / 失败请求均为 0 | [ui-e2e.json](_evidence/final-delivery/ui-e2e.json)、[截图索引](_evidence/final-delivery/README.md) |
| 报告成稿（v2.0 归档） | 当时由 Word 渲染 PDF，并以独立工具对照 v20 页码映射核验 | **53 页**；TOC 47/47 匹配 PDF；68 锚点；正文可抽取 53/53 页 | [v2.0 核验日志](_evidence/final-delivery/logs/report-check.log)；`report/build/v20-pages-actual.json` 仅留 Git 历史 |

环境与版本快照见[最终阶段环境记录](_evidence/final-delivery/environment.txt)。本工作区使用 Python 3.14.8；测试库位于 `_probe/pylibs` 并通过 PYTHONPATH 注入，不混入运行时依赖；运行依赖以 `requirements.lock` 和 `requirements.txt` 为准。

### 2.0 交付后 v0.2.0 功能增量（自动化与规范化复验，独立于 v2.0 冻结读数）

以下为新增后端与工作台入口后的本地自动化读数及交付后的规范化复验；不改写 2 节表中 v2.0 的历史读数，也不代表完整生产验收：

| 检查 | 命令 / 对象 | 本次读数 | 边界 |
|------|-------------|----------|------|
| 全量自动化测试 | `python -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider`（规范化复验实际执行入口） | **79 passed, 43 subtests passed**，0 failed / 0 skipped，用时 62.35 s | 新增 6 项 `tests/test_phase2.py` 集成用例（含 8 subtests），走进程内 FastAPI TestClient，并非新增真实网络服务 E2E |
| 分支覆盖率 | `python -X utf8 -m coverage report -m --fail-under=80` | **84%**（3225 statements / 432 missed / 842 branches / 170 partial），阈值通过 | 仅 Python 进程内覆盖率，不含工作台 JS |
| 静态检查 | `python -X utf8 -m ruff check .` | `All checks passed!` | 不检查静态前端脚本语义；本次另行以 `node --check` 验证 `web/index.html` 内联脚本语法通过 |
| 轻量契约 | `python -X utf8 tools/validate_contract.py` | **PASS**；31 operations / 11 app_writes / 71 schemas / 255 refs | 静态一致性/覆盖检查；规范化修复后另断言 Health 的 `contract_version` 常量、示例与 `info.version` 一致，不是性能或真实 HTTP 测试 |
| 文档规范 | `python -X utf8 tools/check_docs.py` | `DOCS_CHECK_OK markdown=23 local_links=354 anchors=11 portable_current_docs=PASS` | 静态检查已跟踪 Markdown 的本地链接、标题锚点与当前文档的可移植性；不替代 Word/PDF 渲染审阅 |
| 冻结回归与报告静态核验（规范化阶段） | `python -X utf8 tests/regression.py`；当时的报告检查 | 四场回归 **4/4 PASS**、门禁通过；当时归档的 v2.0 报告为 53 页、68 个文本锚点、53/53 页可抽取文本 | 规范化修复未改数值或归档报告；该阶段未重发报告。后续同步稿的独立核验见下文当前 v2.2 小节 |
| 容器/真实 HTTP（远端 CI） | 原增量提交 `ee757b9` 的 GitHub Actions run `52124737887` | `verify` 与 `container-build-and-http` 均成功 | 托管 runner 的容器作业走既有 HTTP 黄金路径，不执行新增调度/校正 UI 的浏览器点击；浏览器新入口仍未新增 E2E。远端归档不因本地重编报告而重写 |
| 规范化提交远端 CI | 提交 `33a8bc5` 的 [run 52126602284](https://github.com/AsPang06/qinghe-forecast/actions/runs/52126602284) | `verify`（含新增文档规范步骤、Redocly、隔离恢复演练）与 `container-build-and-http` 均成功 | 仍只覆盖既有真实 HTTP 黄金路径与计划内自动化；不等同于新增 UI 的浏览器 E2E 或生产验收 |

新增自动化覆盖重点：数据库从旧表结构迁移/幂等建表；手工/每日/汛期方案登记与调度游标；到期创建、前序成功后下一窗口、失败阻断与 exhausted 终态通知；值班长校正 queued 初态、旧快照保留、新快照冻结与审计、RBAC、幂等、参数/状态冲突防护以及 worker 持久化边界。工作台仅为静态语法通过，后端单元测试通过不等同于 UI 人工或自动化验收通过。

### 2.0.1 当前 v2.2 课件对齐复验（当前工作树）

以下读数为 v2.2 课件对齐补强后的当前工作树复跑；它不改写上方 v0.2.0 阶段读数或 v2.0 冻结证据。原始输出保存在 [report/build/](report/build/) 的 `v22-*` 日志中。

| 检查 | 当前命令 / 对象 | 当前读数 | 边界 |
|------|------------------|----------|------|
| 全量自动化 | `python -X utf8 -m pytest tests -q -p no:cacheprovider` | **82 passed、43 subtests passed，0 failed / 0 skipped**；含 `tests/test_scheme_delete.py` 3 项受控删除集成用例 | 进程内 TestClient 与临时库，不是新增真实网络或浏览器 E2E |
| 语句与分支覆盖率 | `coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider`；`coverage report -m --fail-under=80` | **84%**（3267 statements / 435 missed / 856 branches / 173 partial），阈值 80% 通过 | 仅 Python `src/`；不含工作台 JS、模型子进程或真实 HTTP/UI |
| Ruff 静态检查 | `python -X utf8 -m ruff check .` | `All checks passed!`，exit 0 | 规则 E4/E7/E9/F 与既定忽略项；不是完整类型证明 |
| 冻结回归 | `python -X utf8 tests/regression.py` | **4 / 4 PASS**；最大 DC 降幅约 `1.478e-5`，远低于 0.01 门限 | 冻结资料四场合成历史复现，不是新实测率定或真实洪水泛化 |
| 轻量契约 | `python -X utf8 tools/validate_contract.py` | **PASS**；**32 operations / 12 app_writes / 71 schemas / 264 refs**；新增管理员 DELETE 方案操作、幂等键、引用保护及角色矩阵 | 静态契约/权限/信任边界检查，不是渗透、性能或真实 HTTP 测试 |
| 文档一致性 | `python -X utf8 tools/check_docs.py` | `DOCS_CHECK_OK markdown=23 local_links=384 anchors=11 portable_current_docs=PASS` | 本地链接、锚点与当前文档可移植性静态检查；不替代人工内容审核或 PDF 目检。见[日志](report/build/v22-docs.log) |
| v2.2 报告 | `tools/build_report_v22.py --pages report/build/v22-pages-actual.json`；LibreOffice 导出；`tools/check_report_v22.py --pdf … --expect …` | **36 页**（含封面，印刷页码 0–35）；目录 **47/47**、关键文本锚点 **56**、可抽取文本页 **36/36**，日期/钟点中性检查通过 | 独立抽取 PDF 文本对照目录与实际页码；本版未重跑 Word；v2.0/v2.1 归档件只在 Git 历史中，未改写 |
| 真实 HTTP、Edge、备份恢复、容器与远端 CI | v2.2 本轮未重跑 | 沿用第 2.2 节及报告表 6-3 的既有归档：原生双进程 HTTP、无头 Edge 42/42、隔离恢复和托管 runner 容器 HTTP 各自只证明所属基线 | 归档覆盖基础业务路径，不等于 v2.2 新删除按钮、v0.2.0 调度/校正控件已有真实浏览器 E2E；本轮没有一键 Compose 或远端 CI 新结论 |

**受控删除补强范围：** 管理员可在幂等键保护下软删除未使用方案；仅非活动且无预报、无调度槽位的方案可删，系统写不可变墓碑、保留历史方案/修订/预报/审计，删除后从普通读路径隐藏，墓碑及原修订不可更新或删除。工作台删除入口仅做静态语法检查，后端集成验证通过不等同于真实浏览器点击验收。

**当前同步报告的核验：** v2.2 由 `tools/build_report_v22.py --pages report/build/v22-pages-actual.json` 重编，再以 LibreOffice 渲染为 PDF；`tools/check_report_v22.py` 默认核验当前交付件与 v22 页码映射。当前核验日志见 [v22-report-check.log](report/build/v22-report-check.log)，正文不写具体日历日期或钟点；历史同步稿 v2.1 的 DOCX/PDF 与核验记录已退出当前树，只保留在 Git 历史中作版本对照。

### 2.1 模型回归

| 场次 | 参数集 | DC | 冻结参考 | DC 降幅（参考 − 当前） | RMSE | 判定 |
|------|--------|-----|----------|--------------------------|------|------|
| event1 | 率定 1 | 0.99973309 | 0.99973805 | +4.959e-06 | 1.227 | PASS |
| event2 | 率定 2 | 0.99838818 | 0.99838771 | −4.761e-07 | 9.158 | PASS |
| event3 | 率定 3 | 0.99971539 | 0.99973017 | +1.478e-05 | 3.094 | PASS |
| event4 | 检验 | 0.99906088 | 0.99905639 | −4.490e-06 | 3.488 | PASS |

门禁为任一场 DC 下降不超过 0.01；四场全部通过。该结果仅证明对冻结资料的回归保持，不代表新流域、缺资料条件或生产运行中的精度保证。完整数值论证见报告第 6 章。

### 2.2 较早阶段的容器证据边界

较早阶段的证据索引（[容器路线阶段记录](_evidence/model-service-containerization/README.md) 第 5 节与[产品治理阶段记录](_evidence/business-control-and-issuance/README.md)）记录了当时在 Windows 11 + Docker Desktop（WSL2）下实际构建并启动 Compose、两个服务 healthy，以及 Compose 下的 HTTP 黄金路径通过；容器路线未驱动无头 Edge。此后代码、文档与报告继续演进，因此该证据只证明容器化路线在所属阶段可运行，不代替最终版本的原生双进程与 Edge 实测，也不宣称最终容器镜像已重验。

交付后补强见[最终增量容器与备份恢复实测](_evidence/post-delivery-hardening/README.md)：最终代码先经本机旧镜像**离线**增量重建，在隔离 Compose 中通过回环 HTTP E2E，容器内 26 个代码/配置/前端文件与宿主最终树 SHA-256 全部一致；仓库 `compose.yaml` 的原 `--build` 在本机 Windows 拉取元数据失败，失败日志保留，离线成功不冒充该次联网成功。随后 [GitHub Actions run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695) 的独立容器作业在全新 GitHub 托管 Linux runner 上在线执行 `docker compose build --no-cache`，实际拉取固定摘要基镜像、构建两服务并将容器启至 `healthy`，真实回环 HTTP E2E `pass=true`（5.884 s）；`verify` 的既有质量门禁与隔离备份恢复/重启演练也通过（`pass=true`、6.982 s，审计 15→18、通知 8 行）。这补齐了托管 Linux runner 的在线干净构建与 CI 恢复演练证据，但不改写本机 Windows 失败；本轮没有在 CI 重跑无头 Edge UI，也不构成压力、安全或生产验收。原始文件、日志节选与哈希见[远端 CI 归档](_evidence/post-delivery-hardening/remote-ci/README.md)。

## 3. 复现与增量复核

以下为可移植的复跑命令；普通环境先安装 `requirements-dev.txt`，需要外部测试库时再将对应目录加到 `PYTHONPATH`。脚本使用工作区或临时 SQLite 及临时端口；重跑会改写指定的输出或截图。要追溯最终阶段原始结果，请读取[最终阶段证据](_evidence/final-delivery/README.md)，不要覆盖原始证据。

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src'
$py = 'python'
& $py -X utf8 tests/regression.py
& $py -X utf8 -m pytest tests -q -p no:cacheprovider
& $py -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
& $py -X utf8 -m coverage report -m --fail-under=80
& $py -X utf8 -m ruff check .
& $py -X utf8 tools/validate_contract.py
& $py -X utf8 tools/check_docs.py
& $py -X utf8 tools/check_report_v22.py
```

当前总结报告同时提供可编辑的 Word 稿与交付 PDF。若需从数据重建，`tools/build_report_v22.py --pages report/build/v22-pages-actual.json` 按当前页码映射生成 DOCX，再用 LibreOffice 无头转换导出 PDF 并复制到 `report/`，随后运行 `python -X utf8 tools/check_report_v22.py`（默认对照 v22 映射并执行当前口径校验）。当前定稿经 LibreOffice 渲染，核验输出保存在 [v22-report-check.log](report/build/v22-report-check.log)。重建会改变文档时间戳与哈希，不应冒充已交付件。历史 v2.1 与 v2.0 的 Word、旧版脚本、旧图和页码映射只在 Git 历史中保留；当前树只维护 v2.2 的独立生成器、共享样式模块 `tools/report_common.py` 与核验器，冻结阶段证据仍见[冻结阶段证据](_evidence/final-delivery/README.md)。

真实服务的黄金路径见 [HTTP 端到端取证脚本](scripts/smoke_day28.py) 与 [无头 Edge 验收脚本](scripts/ui_smoke_day28.mjs)。较早阶段的基础冒烟 [基础 HTTP 冒烟脚本](scripts/smoke_http.py) 不是最终证据的生产脚本。UI 脚本默认把输出写到较早阶段的证据目录；复跑时请用 `QINGHE_EVIDENCE_DIR`、`QINGHE_UI_WORK_DIR` 指向独立目录。脚本固定使用本机 Edge 路径，换机器需调整浏览器路径。运维检查、参数快照、导出与备份恢复步骤见 [RUNBOOK](docs/RUNBOOK.md)。部署定义保留于 [compose.yaml](compose.yaml) 与 [Dockerfile](Dockerfile)，是容器路线的可复现定义；v2.0 最终验收时未重跑镜像构建与启动门禁，后续已分别记录本机离线增量运行与失败的本机 Windows 联网构建（[闭环补强证据](_evidence/post-delivery-hardening/README.md)），以及 GitHub 托管 Linux runner 的在线干净构建与最终容器 HTTP 实测（[远端 CI 归档](_evidence/post-delivery-hardening/remote-ci/README.md)、run `52116585695`）。

单机备份恢复演练可直接复跑 [备份恢复演练脚本](scripts/backup_restore_drill.py)：它会以 SQLite 在线备份 API 备份两个数据库，在独立目录/随机回环端口恢复并核对业务指纹，增加一次预报/签发/通知后重启复核完整性与审计链。命令、参数与实测读数见 [RUNBOOK 第 7 节](docs/RUNBOOK.md#7-备份恢复与重启已演练的单机脚本)。请使用新的空目标目录与新的结果文件，不要覆盖原始证据。该脚本已纳入 CI `verify`，[run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695) 实际演练 `pass=true`、6.982 s，原始结果在[远端 CI 归档](_evidence/post-delivery-hardening/remote-ci/README.md)；它按代码提交触发，不是生产环境的自动定时备份或灾备。

## 4. 仓库导航与发布基线

```text
qinghe-forecast/
  README.md                         本页：系统组成、阶段路线与复核入口
  docs/                             需求规格（含附录 A/B/C/D）、测试与验收报告、RUNBOOK
  report/                           仅当前 v2.2 的总结报告 DOCX/PDF；report/build/ 保存当前页码映射与核验日志
  src/xaj/                          新安江内核、数据验证与指标
  src/qinghe/                       模型服务、应用 API、RBAC、领域服务、存储、可观测性
  web/                              预报工作台静态页面
  openapi.yaml                      OpenAPI 契约
  configs/                          参数与质控配置
  data/golden/                      冻结黄金资料与指纹
  tests/                            单元、集成、契约、回归
  scripts/                          HTTP / 无头 Edge 端到端取证
  tools/                            契约、报告构建与检查、文档链接/锚点/可移植性检查
  _evidence/                        各阶段运行证据（只追加，不改写历史）
  Dockerfile, compose.yaml          容器部署定义；.github/ 为 CI（verify + 容器验收）
```

- **仓库精简：** 已从当前树移除草稿及 v1.0、v2.0、v2.1 的旧报告副本、仅旧版使用的两张架构/时序图、旧报告生成器与核验器、以及旧版页码映射/日志；历史提交 `f1b5b23` 仍可完整取回这些文件，当前的 `v2.2` 交付件和 `_evidence/` 原始证据不受影响。
- **运行证据：** v2.0 冻结阶段的原始索引见[最终阶段证据](_evidence/final-delivery/README.md)，交付后增量见[v0.2.0 增量与复验记录](_evidence/scheduled-forecast-increment/README.md)；当前 v2.2 的自动复跑、报告重编与独立核验见 [v22 报告核验日志](report/build/v22-report-check.log) 及第 2.0.1 节所列 `report/build/v22-*` 日志。其他阶段证据目录按阶段保留，只代表各自阶段；旧报告 v0.x/v1.0、v2.0、v2.1、旧 SRS 正文和旧日志不追溯改写，其归档文件只留 Git 历史，不替代当前报告或当前复跑结果。
- **最终发布件：** 本地标签 `v2.0-final` 指向包含代码、SRS、报告 DOCX/PDF、证据索引与备份说明的最终交付提交。最终校验覆盖层的 SHA-256 清单与独立复核结论保存在本地备份目录；GitHub 仓库保留完整的发布提交历史。
- **验证边界：** v2.0 最终报告的门禁与端到端验收均为本地实测，当时未引用远端 CI；交付后补强另行记录 GitHub Actions 的实测，不把它写回 v2.0 原始验收。后续 [run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695) 已分别验证托管 Linux runner 的在线干净构建/容器 HTTP 与 CI 隔离恢复演练；带入 v0.2.0 增量的 [run 52124737887](https://github.com/AsPang06/qinghe-forecast/actions/runs/52124737887) 及规范化提交的 [run 52126602284](https://github.com/AsPang06/qinghe-forecast/actions/runs/52126602284) 两作业也已成功，详见[v0.2.0 增量记录](_evidence/scheduled-forecast-increment/README.md)。本机 Windows 联网失败记录仍保留，不同环境与结论不能混写。工作区外备份仍是本地资产，不随 GitHub 仓库发布。
- **后续事项：** 按课程第四讲选做口径，O1 实时校正、O2 超警自动判别与消息联动、O3 集合预报尚未实现；O4 基础工作台已交付但新增调度/校正/删除控件没有新增真实浏览器 E2E。生产级真实部署与 TLS 反向代理、容量/并发/长稳、多节点高可用与异地灾备、跨浏览器与安全渗透、真实第三方通知通道、生产自动定时备份及失败告警等也仍待完成。当前同步报告 v2.2 第 7 章区分已实现、已有归档证据与未验收范围；历史报告 v2.1、v2.0 第 7 章保留各自阶段口径。已完成且仅限各自范围的事项——本地离线增量容器、本机单机恢复演练、托管 runner 在线干净构建与容器 HTTP、把隔离恢复演练纳入 CI——不列作未验证，但都不等同于上述生产验收；原清单中的“干净环境在线重建未验证”仅在托管 Linux runner 范围内关闭，本机 Windows 仍未通过。

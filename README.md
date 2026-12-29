# 青河流域洪水预报系统（二期）

青河流域洪水预报系统把新安江水文模型封装为可查询、可预报、可复核、可签发、可复盘、可审计的防汛业务应用。系统覆盖从资料导入到正式产品与审计追溯的完整闭环：**资料入库与质控 → 方案与版本治理（参数集版本登记、灰度与回滚）→ 手工/自动调度预报 → 复核签发与更正 → 通知、监控和审计**；并支持**历史场次回放、两条成功预报只读对比、误差分析 CSV 导出**。

本仓库包含数值内核、独立模型服务、业务应用、浏览器工作台、OpenAPI 契约、容器部署、自动化测试与工程文档。代码与 [OpenAPI 契约](openapi.yaml) 版本为 `0.2.0`；现行随仓库分发报告为 [总结报告 v4.0](report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf)（DOCX 同名 `.docx`），与当前 103 项测试、86% 覆盖率及 R4/R6/R8/R9 口径一致，最新读数以[测试报告](docs/测试报告.md)为准。归档的 v2.2/v2.3/v3.0 报告保留在 `report/`，不再作为现行分发报告或测试口径来源。

## 1. 项目成果

| 成果 | 交付内容 |
|---|---|
| 可审计的业务闭环 | 资料与质控告警、不可变输入快照、异步预报、值班长复核/签发/显式更正、通知 outbox、运行监控与哈希链审计贯通一体。 |
| 独立可信的数值链路 | `src/xaj/` 实现三水源新安江模型；独立 `model-service` 负责计算并持有自己的 SQLite 作业库，应用只通过受令牌保护的 HTTP 调用，不直接写模型库。 |
| 可治理的模型与方案 | 模型版本仅启动时只读登记；参数集可在启动或运行期以只读 YAML 登记新版本（只追加、哈希冻结、审计留痕、不覆盖已有版本）；管理员可对同模型下的参数集版本启动灰度（按任务请求标识稳定分桶）、调整灰度比例、晋升或回滚；方案按修订留痕，支持手工、每日、汛期三种调度，支持排队期初态校正，以及保留历史的管理员受控删除。 |
| 产品与证据不可变 | 签发产品冻结为只读 JSON 与摘要，更正形成可追溯的线性链；审计只追加并哈希串联，原始资料、快照、指标与墓碑均受数据库约束保护。 |
| 历史场次复盘 | 预报员可基于冻结快照与版本回放历史场次；两条成功预报可做只读对比（逐时段模拟差与指标差 `other − base`）；成功预报可导出逐时段 CSV 与误差分析 CSV（逐时段残差 + 指标汇总）；对比与导出不写库、不产生任务或产品。 |
| 完整工作台与运维能力 | 原生 HTML/JS 工作台覆盖登录、资料、方案、预报、对比与误差分析导出、产品、质控、监控、审计与治理操作；提供健康检查、结构化 JSONL 日志、通知投递、单机备份恢复/重启演练和 Docker Compose 部署。 |
| 可验证的工程质量 | **103 项测试（含 60 个子测试）通过**，本次重测分支综合覆盖率 **86%**（`--fail-under=80` 通过），Ruff 通过，四场冻结回归 4/4（归档结果）；OpenAPI 轻量检查 **42 operations / 17 app_writes / 84 schemas / 348 refs**；无头 Edge 本次实测课程 UC3 流程 `checks=23 screenshots=1`、基础工作台回归 `checks=42 screenshots=9`、新增控件 `checks=24 screenshots=3`；本机双进程 HTTP、备份恢复与容器 HTTP 验证为归档证据。 |
| 可配置的质量与精度等级 | 质控范围/跳变阈值、严重级别与缺测哨兵在 `configs/qc/rules.yaml` 中配置并在启动时校验；监控滚动天数与精度等级阈值可经环境变量配置；新增范围/跳变质控规则与 `qc_alerts` 旧库迁移；精度等级在应用层判定，不修改冻结数值内核。 |

**权限与信任边界。** 角色固定为 `forecaster`、`chief`、`admin`、`inspector` 四个，无其他别名：`forecaster` 负责起报与回放；`chief` 负责退回、签发、更正及排队初态校正；`admin` 负责方案配置、生命周期、受控删除、参数集查询与运行期登记、灰度/晋升/回滚、审计与监控；`inspector` 负责质控告警确认并查看监控。对比、逐时段 CSV 导出与误差分析导出对四个已登录角色只读开放。所有入口均经服务端 RBAC 校验。模型请求只携带版本引用（含已登记的冻结 YAML 与 SHA-256）、输入数组、初态与幂等键，不接收原始可调参数、用户身份或数据库连接。

**课程范围对照。** 必做 **M1 数据入库与质控、M2 预报流水线、M3 结果管理、M4 方案管理、M5 留痕**全部实现；选做 **O4 Web 界面（基础工作台）**已交付。选做 O1 实时校正、O2 预警推送（超警自动判别 + 消息通知；本系统仅实现业务事件消息通知，**超警自动判别未实现**）、O3 集合预报未实现。编号口径详见 [SRS](docs/SRS.md)。

## 2. 系统架构

```text
浏览器 / API 客户端
        │  HTTP · Bearer 会话 · Idempotency-Key
        ▼
App 进程  :8000  —— 工作台 / API / 健康检查 / RBAC
  ├─ 业务服务 + SQLite 应用库（WAL、约束、不可变触发器、审计哈希链）
  └─ 进程内 worker：ForecastWorker · OperationsWorker · ScheduleWorker
        │  HTTP · X-Internal-Token · 冻结版本引用与输入
        ▼
Model 进程  :8001  —— 独立作业库 + asyncio 计算队列 + 新安江数值内核
```

![青河流域洪水预报系统总体架构](docs/diagrams/architecture.png)

设计要点：

- **业务一致性优先。** 起报先持久化不可变快照与 `queued` 任务，再由 worker 认领执行；事务不跨外部模型调用，失败按严格状态机进入明确终态。
- **模型与治理解耦。** 数值内核不依赖 FastAPI 或 SQLite；模型服务只负责受控计算，不参与签发、权限或方案治理。
- **事实只追加、不回写。** 快照、过程线、指标、正式产品、修订、幂等响应与删除墓碑均有不可改写约束；更正、回放与复盘对比/导出基于既有事实，不覆盖历史。
- **只读复盘。** 对比与误差分析导出是从既有成功预报读取的只读查询，不创建任务、不写业务表、不产生产品。

详细设计见[总体架构](docs/architecture.md)、[领域模型](docs/domain-model.md)与[架构决策记录](docs/adr/0001-modular-monolith-and-model-service.md)。

## 3. 快速运行

已验证环境：Windows 11、Python 3.14.8。运行依赖见 [requirements.txt](requirements.txt)，测试与工具依赖见 [requirements-dev.txt](requirements-dev.txt)。以下为 PowerShell 示例：

```powershell
python -m pip install -r requirements.txt
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<随机内部令牌>'
$env:QINGHE_MODEL_URL = 'http://127.0.0.1:8001'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 个字符的本地引导口令>'

# 终端 A：独立的模型服务，默认监听 127.0.0.1:8001
python -X utf8 -m qinghe.model_service

# 终端 B：业务应用与工作台，默认监听 127.0.0.1:8000
python -X utf8 -m qinghe.api
```

- 两个进程必须使用相同的 `QINGHE_INTERNAL_TOKEN`；未配置令牌时模型服务拒绝启动，应用的健康检查会将模型依赖报告为不可用。
- 设置 `QINGHE_BOOTSTRAP_PASSWORD` 后，首次启动创建 `forecaster`、`chief`、`admin`、`inspector` 四个本地演示账号（口令相同，仅用于本机演示）。
- 访问 `http://127.0.0.1:8000/ui/`；`GET /health` 汇总数据库、参数注册表、模型服务和通知投递状态。SQLite 默认位于 `var/`，JSONL 运行日志默认位于应用数据库旁的 `logs/`。
- 启动时由 `bootstrap_application` 登记只读参数/模型版本并幂等导入四场黄金资料；运行期管理员可通过 `POST /api/v1/param-sets` 追加登记新的参数集版本，并通过 `POST /api/v1/schemes/{scheme_id}/rollouts`、`POST /api/v1/rollouts/{rollout_id}/canary|promote|rollback` 管理灰度、晋升与回滚；`OperationsWorker` 轮询收件箱吸收质控来报（默认 5.0 s），`ScheduleWorker` 推进到期预报窗口（默认 5.0 s）。
- 可选启动配置（均有默认值，非法值启动即报错）：`QINGHE_MONITORING_ROLLING_DAYS`（默认 7，正整数）、`QINGHE_ACCURACY_GRADE_THRESHOLDS`（默认 `0.90,0.70,0.50`，三个严格递减且位于 `[0,1)` 的数值）；质控范围/跳变阈值、严重级别与缺测哨兵在 `configs/qc/rules.yaml` 的 `rules.range_violation`、`rules.jump_violation`、`missing_sentinels` 中配置。详见[运行手册](docs/RUNBOOK.md)。

也可以使用 [compose.yaml](compose.yaml) 运行容器化的 `model-service` 与 `backend`：

```powershell
$env:QINGHE_INTERNAL_TOKEN = '<随机内部令牌>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 个字符的本地引导口令>'
docker compose up -d --build
docker compose ps
```

镜像使用多阶段构建、非 root 用户、只读根文件系统、健康检查与命名数据卷。删除命名卷会清空其中的演示数据。完整环境变量、排障与备份恢复操作见[运行手册](docs/RUNBOOK.md)。

## 4. 验证结果

| 验证项 | 当前结论 |
|---|---|
| 自动化测试 | **2026-12-29 R7 收口实测** `pytest`：**103 passed、60 subtests passed、0 failed、0 skipped**；在课程 UC3 `tests/test_uc3_review.py` 5 项、`tests/test_day30_increments.py` 8 项、企业微信通知 4 项基础上新增 R4 版本登记与灰度回滚 4 项（`tests/test_r4_rollout.py`：参数集登记与不可覆盖、灰度比例与稳定分桶、晋升/回滚与任务冻结版本、权限与状态冲突）；本次实跑命令与口径见[测试报告](docs/测试报告.md) |
| 分支覆盖率 | 本次重测 **86%**（3916 statements / 465 missed / 1058 branches / 213 partial），`coverage report --fail-under=80` 通过（本次口径见[测试报告](docs/测试报告.md)） |
| 数值回归 | 四场冻结洪水 **4/4 PASS（归档结果）**，最大 DC 降幅 `1.478e-5`，门限为单场不超过 `0.01`（`report/build/v22-regression.json`） |
| 静态与契约 | Ruff 本次重测全部通过；OpenAPI 轻量检查通过：**42 operations / 17 app_writes / 84 schemas / 348 refs**（`info.version` 0.2.0）。在课程 UC3 对比与误差分析操作基础上，R4 新增参数集运行期登记（`registerParamSet`）、灰度查询/启动/调整/晋升/回滚（`listSchemeRollouts`、`startRollout`、`getRollout`、`listRollouts`、`changeRolloutCanary`、`promoteRollout`、`rollbackRollout`）及对应请求/响应模型 |
| 课程 UC3 历史场次复盘（新增） | 自动化 5 项覆盖；无头 Edge 课程 UC3 对比与误差分析流程 `UI_E2E_OK checks=23 screenshots=1`，控制台错误、运行时异常、失败请求均为 0；证据 `_evidence/forecast-review/ui-e2e.json`、`ui-forecast-compare.png`，日志 `report/build/uc3-ui-e2e.log`（由报告构建归档） |
| 无头 Edge 基础工作台回归 | `UI_E2E_OK checks=42 screenshots=9`（脚本实际口径，即 42 checks、9 screenshots；不是“42/42”），控制台错误、运行时异常、失败请求均为 0；证据 `_evidence/forecast-review/regression-ui/ui-e2e.json` 与 9 张 png，日志 `report/build/uc3-ui-regression.log`（由报告构建归档） |
| 本机双进程 HTTP | 归档结果：`pass=true`；四角色 RBAC、方案、起报/退回/签发/回放/更正、质控、监控、审计与通知全链路通过，通知 7 条全部投递（`_evidence/post-delivery-revalidation/README.md`） |
| 单机备份恢复/重启 | 归档结果：`pass=true`；源/快照业务指纹一致，恢复后可读历史并新增业务，审计链 18 条、两库完整性通过（`_evidence/post-delivery-revalidation/README.md`） |
| 本地 Docker 容器 HTTP | 归档结果：双服务 healthy；黄金路径、管理员受控删除、真实调度与游标推进、排队初态校正脚本均 `pass=true`（`_evidence/model-service-containerization/README.md`、`_evidence/post-delivery-revalidation/README.md`） |
| 总结报告 v4.0 | 当前可交付报告为 `report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf`（DOCX 同名 `.docx`）：**122 页**、9 章 + 参考文献 + 附录 A–G、59 个编号表题（含非编号布局表共 64 张）、25 张内嵌图、目录 74/74 回填、143 个 PDF 书签、44 种字体全部嵌入；`tools/check_report_v4.py` **50/50 PASS**（`report/build/v40-report-check.log`）。报告与当前 103 passed / 60 subtests / 86% 覆盖率、R4/R6/R8/R9 及 R7 封版记录一致；归档 v3.0（116 页、87 项旧口径）与 v2.3（29 页、目录 44/44）仅作历史 |

四场冻结回归结果（归档，来自 `report/build/v22-regression.json`）：

| 场次 | 当前 DC | 冻结参考 DC | RMSE（m³/s） | 判定 |
|---|---:|---:|---:|---|
| event1 | 0.99973309 | 0.99973805 | 1.227 | PASS |
| event2 | 0.99838818 | 0.99838771 | 9.158 | PASS |
| event3 | 0.99971539 | 0.99973017 | 3.094 | PASS |
| event4（独立检验） | 0.99906088 | 0.99905639 | 3.488 | PASS |

**验证边界。** 自动化测试以 `TestClient`、临时 SQLite 与单元测试为主，不能替代真实浏览器、容量压测或生产环境验收。无头 Edge 基础工作台回归 `checks=42 screenshots=9` 覆盖基础业务路径；新增控件验收 `checks=24 screenshots=3` 覆盖自动调度游标、queued 初态校正与受控删除及其权限/错误路径；本次新增的课程 UC3 流程 `checks=23 screenshots=1` 覆盖对比区、只读对比与两类导出按钮；I1/I2 的阈值配置、等级判定与范围/跳变质控目前为后端自动化验证，未新增浏览器点击或旧库升级专项。R4 参数集运行期登记、灰度/晋升/回滚为后端自动化、契约与 admin API 演示，未新增浏览器 UI；参数集仅可登记为新的不可变版本，模型代码/结构与已有参数集版本不可热改，灰度仅针对同模型下参数集版本按任务分桶，不提供分布式路由、模型结构灰度或蓝绿实例。新增调度/初态/删除控件除后端自动化、契约与归档的容器 HTTP 验证外，已有真实浏览器点击，但仍缺键盘、窄屏、可访问性与完整响应式证据。R4 已合并并推送 `main`，GitHub Actions run#30 的 verify 与 container-build-and-http 双作业成功；本次 v4.0 收口提交再次通过 GitHub Actions 并打 tag `m4-final`（见 docs/handover/04-R7收口冲刺与最终交接.md）。R9 的本机回环压测原始读数已归档，99.9% 可用率与 5 年留存已由小组决定从验收范围删除。本报告 v4.0 已按最新读数重建，v3.0 的 87 项旧口径仅作历史快照。系统面向单机演示：不提供生产 TLS/反向代理、多节点高可用、分布式调度、异地灾备、自动定时备份、跨浏览器矩阵、安全渗透或短信/政务网关等第三方实网联调（企业微信群机器人已接入）。详细方法、证据与限制见[测试报告](docs/测试报告.md)。

## 5. 文档与交付物

| 文档 | 内容 |
|---|---|
| [总结报告 v4.0（PDF）](report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf) / [DOCX](report/青河流域洪水预报系统（二期）总结报告_v4.0.docx) | 现行分发报告：数值基础、需求、领域模型、系统架构、交付成果与验证、二期收口（附录 G）、课程要求对照与后续路线；对照课程 M1–M5 与 O1–O4。归档 v2.2 / v2.3 / v3.0 仅作历史。 |
| [软件需求规格说明](docs/SRS.md) | 统一编号的课程 UC1–UC5 用例视图、FR-01–FR-28 功能需求、E-01–E-04 扩展能力、NFR-01–NFR-06（性能/时效/可用/安全/审计/可维护）与实测/裁剪口径、追溯矩阵。 |
| [总体架构](docs/architecture.md) | 五层逻辑架构、两进程部署、关键机制与技术选型（含只读复盘链路）。 |
| [领域模型](docs/domain-model.md) | 26 张应用库表（含 27 个不可变触发器）、实体关系、状态机与核心业务不变量；参数集无状态字段，版本只追加登记，灰度记录与任务分桶绑定只追加留痕。 |
| [测试与交付验证报告](docs/测试报告.md) | 验证范围、环境、命令、自动化/回归/端到端结果、课程 UC3 五项用例与残余风险。 |
| [运行手册](docs/RUNBOOK.md) | 本机与容器启动、配置、日常操作、调度、初态校正、参数集登记与灰度/回滚操作、复盘对比与误差分析导出、故障处理与备份恢复。 |
| [架构决策记录](docs/adr/0001-modular-monolith-and-model-service.md) | ADR 0001–0005：模块化单体、SQLite 事务审计、契约信任边界、冻结参数与回放、可靠性与质量门禁。 |
| [贡献指南](CONTRIBUTING.md) | 分支与提交、不可破坏的领域事实、提交前验证与文档写作规范。 |

工程图由 [tools/generate_diagrams.py](tools/generate_diagrams.py) 生成，包括[总体架构](docs/diagrams/architecture.png)、[业务流程](docs/diagrams/business-flow.png)与[实体关系图](docs/diagrams/er.png)。总结报告 v4.0 的 DOCX/PDF 由 [tools/build_report_v4.py](tools/build_report_v4.py) 从 DOCX 源重建并导出 PDF，[tools/check_report_v4.py](tools/check_report_v4.py) 核验 50/50 项通过，日志见 `report/build/v40-build.log`、`v40-report-check.log`；归档的 v2.3 构建与核验脚本保留为 [tools/build_report_v23.py](tools/build_report_v23.py) 与 [tools/check_report_v23.py](tools/check_report_v23.py)。

运行验证的原始日志、结果 JSON 与截图保存在 [`_evidence/`](_evidence/README.md)。最新证据入口为[预报复盘证据](_evidence/forecast-review/README.md)（课程 UC3 对比与误差分析 E2E、基础工作台 42 checks 回归与 9 张截图）；其余主题见[证据索引](_evidence/README.md)。原始证据保留机器生成的现场字段，作为可复核附件，不改变本页与现行工程文档所描述的最终系统行为。

## 6. 仓库结构

```text
qinghe-forecast/
  README.md                 项目总览与成果
  docs/                     需求（SRS）、架构、领域模型、测试报告、运行手册、ADR 与设计图
  report/                   总结报告 v4.0（DOCX/PDF，现行）、归档 v2.2/v2.3/v3.0 与构建核验记录
  src/xaj/                  新安江数值内核、输入验证与评价指标
  src/qinghe/               模型服务、应用 API、领域服务、存储、调度与可观测性
  web/index.html            原生浏览器工作台（含对比区与两类导出按钮）
  openapi.yaml              OpenAPI 3.1 契约（0.2.0，42 operations / 84 schemas）
  configs/                  参数方案与质控配置
  data/golden/              冻结黄金资料与指纹
  tests/                    单元、集成、契约、水均衡与回归测试（103 项 + 60 子测试）
  scripts/                  HTTP、无头 Edge 与备份恢复验证脚本
  tools/                    契约、文档、图表与报告生成/检查工具
  _evidence/                原始运行证据与索引（最新：forecast-review/）
  Dockerfile, compose.yaml  容器部署定义
  .github/workflows/ci.yml  GitHub Actions 持续集成
```

## 7. 安全与使用说明

本仓库默认使用回环端口与本地演示账号，可通过环境变量提供引导口令。公开部署前必须替换为高强度随机凭据，并按[运行手册](docs/RUNBOOK.md)补充 TLS、网络隔离、账号管理、外部日志轮转与正式备份策略。不要提交 `.env`、真实凭据、本地数据库或用户数据；日志不记录口令、令牌与认证头。需要重置演示环境时，停止服务后删除本地 `var/` 并重新设置引导口令即可重建。

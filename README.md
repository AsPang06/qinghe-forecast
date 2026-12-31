# 青河流域洪水预报系统（二期）

青河流域洪水预报系统把新安江水文模型封装为可查询、可预报、可复核、可签发、可复盘、可审计的防汛业务应用。系统覆盖从资料导入到正式产品与审计追溯的完整闭环：资料入库与质控、方案与版本治理、手工与自动调度预报、复核签发与更正、通知监控与审计，并支持历史场次回放、成功预报只读对比和误差分析 CSV 导出。

代码与 [OpenAPI 契约](openapi.yaml) 版本为 `0.2.0`。交付报告为 [总结报告 v4.2](report/青河流域洪水预报系统（二期）总结报告_v4.2.pdf)（[DOCX](report/青河流域洪水预报系统（二期）总结报告_v4.2.docx)）。当前 `main` 已通过 GitHub Actions 的 `verify` 与 `container-build-and-http` 两个作业；`m4-final` 是前期交付里程碑标签，v4.2 报告与证据更新不改变源码，交付以当前 `main` 与 v4.2 报告核验为准。最终交付摘要见[交付与验收记录](docs/DELIVERY.md)，验证读数见[测试报告](docs/测试报告.md)。

## 1. 功能成果

| 成果 | 交付能力 |
|---|---|
| 可审计业务闭环 | 资料与质控告警、不可变输入快照、异步预报、值班长复核/签发/显式更正、通知 outbox、监控与哈希链审计贯通一体。 |
| 独立数值链路 | `src/xaj/` 实现三水源新安江模型；独立 `model-service` 持有作业库并通过受令牌保护的 HTTP 提供计算，应用不直接写模型库。 |
| 模型与参数治理 | 模型版本启动时只读登记；参数集可在启动或运行期登记新版本（只追加、哈希冻结、不覆盖已有版本）；管理员可对参数集版本启动灰度、调整比例、晋升或回滚；方案按修订留痕，支持手工、每日、汛期三种调度，支持排队期初态校正及管理员受控删除。 |
| 产品与事实不可变 | 签发产品为只读 JSON 并带摘要，更正形成线性链；审计只追加并哈希串联，原始资料、快照、指标与墓碑受数据库约束保护。 |
| 历史场次复盘 | 基于冻结快照与版本回放历史场次；两条成功预报可做只读对比（逐时段模拟差与指标差 `other − base`）；成功预报可导出逐时段 CSV 与误差分析 CSV（残差与指标汇总）；对比与导出不写库、不创建任务或产品。 |
| 工作台与运维 | 原生 HTML/JS 工作台覆盖登录、资料、方案、预报、对比与误差分析导出、产品、质控、监控、审计及治理操作；提供健康检查、结构化 JSONL 日志、通知投递、通知自动重试、单机备份恢复/重启演练与 Docker Compose 部署。 |
| 可配置质量规则 | 质控范围/跳变阈值、严重级别与缺测哨兵在 `configs/qc/rules.yaml` 配置并在启动时校验；监控滚动天数、精度等级阈值与预报重试参数可经环境变量配置。 |

**角色与权限。** 角色固定为 `forecaster`、`chief`、`admin`、`inspector` 四个，无其他别名：`forecaster` 负责起报与回放；`chief` 负责退回、签发、更正及排队初态校正；`admin` 负责方案配置、生命周期、受控删除、参数集查询与运行期登记、灰度/晋升/回滚、审计与监控；`inspector` 负责质控告警确认并查看监控。对比与两类 CSV 导出对四个已登录角色只读开放。所有入口均经服务端 RBAC 校验。模型请求只携带版本引用（含冻结 YAML 与 SHA-256）、输入数组、初态与幂等键，不接收原始可调参数、用户身份或数据库连接。

**课程范围。** 必做 M1 数据入库与质控、M2 预报流水线、M3 结果管理、M4 方案管理、M5 留痕全部实现；选做 O4 Web 基础工作台已交付。选做 O1 实时校正、O3 集合预报未实现；O2 预警推送已实现超警自动判别（预报模拟流量对照可配置警戒/保证流量阈值，生成预警记录与通知）及消息通知（本地 JSONL / webhook / 企业微信群机器人真实送达）。需求编号与逐条验收见 [SRS](docs/SRS.md)。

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

- 业务一致性优先：起报先持久化不可变快照与 `queued` 任务，再由 worker 认领执行；失败按状态机进入明确终态。
- 模型与治理解耦：数值内核不依赖 FastAPI 或 SQLite；模型服务只负责受控计算，不参与签发、权限或方案治理。
- 事实只追加：快照、过程线、指标、正式产品、修订、幂等响应与删除墓碑均受不可改写约束；更正、回放与复盘基于既有事实。
- 只读复盘：对比与误差分析导出是只读查询，不创建任务、不写业务表、不产生产品。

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

- 两个进程须使用相同的 `QINGHE_INTERNAL_TOKEN`；未配置令牌时模型服务拒绝启动，应用健康检查会将模型依赖报告为不可用。
- 设置 `QINGHE_BOOTSTRAP_PASSWORD` 后，首次启动创建四个本地演示账号（口令相同，仅用于本机演示）。
- 访问 `http://127.0.0.1:8000/ui/`；`GET /health` 汇总数据库、参数注册表、模型服务和通知投递状态。SQLite 默认位于 `var/`，JSONL 运行日志默认位于应用数据库旁的 `logs/`。
- 启动时由 `bootstrap_application` 登记只读参数/模型版本并幂等导入四场黄金资料。运行期管理员通过 `POST /api/v1/param-sets` 追加参数集版本，通过 `POST /api/v1/schemes/{scheme_id}/rollouts` 与 `POST /api/v1/rollouts/{rollout_id}/canary|promote|rollback` 管理灰度；`OperationsWorker` 轮询收件箱吸收质控来报（默认 5.0 s），`ScheduleWorker` 推进到期预报窗口（默认 5.0 s）。
- 可选配置：`QINGHE_MONITORING_ROLLING_DAYS`（默认 7，正整数）、`QINGHE_ACCURACY_GRADE_THRESHOLDS`（默认 `0.90,0.70,0.50`，三个严格递减且位于 `[0,1)` 的数值）；质控范围/跳变阈值、严重级别与缺测哨兵位于 `configs/qc/rules.yaml`。详见[运行手册](docs/RUNBOOK.md)。

容器运行：

```powershell
$env:QINGHE_INTERNAL_TOKEN = '<随机内部令牌>'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 个字符的本地引导口令>'
docker compose up -d --build
docker compose ps
```

镜像使用多阶段构建、非 root 用户、只读根文件系统、健康检查与命名数据卷；删除命名卷会清空演示数据。完整环境变量、排障与备份恢复操作见[运行手册](docs/RUNBOOK.md)。

## 4. 验证结果

| 验证项 | 结果 |
|---|---|
| 自动化测试 | `pytest`：**109 passed、60 subtests passed、0 failed、0 skipped**。覆盖参数集版本登记与灰度回滚（`tests/test_r4_rollout.py` 4 项）、课程 UC3 历史场次复盘（`tests/test_uc3_review.py` 5 项）、配置化与质控（`tests/test_day30_increments.py` 8 项）、超警预警（`tests/test_o2_warning.py` 6 项）及企业微信通知 4 项。 |
| 分支覆盖率 | **86%**（4121 statements / 485 missed / 1130 branches / 229 partial），`coverage report --fail-under=80` 通过。 |
| 四场冻结回归 | **4/4 PASS**，最大 DC 降幅 `1.478e-5`，单场门限 `0.01`；结果见 `report/build/v41-regression.json`。 |
| 静态与契约 | Ruff `All checks passed!`；OpenAPI 轻量检查：**44 operations / 18 app_writes / 88 schemas / 365 refs**（`info.version` 0.2.0）。版本治理操作包括 `registerParamSet`、`listSchemeRollouts`、`startRollout`、`getRollout`、`listRollouts`、`changeRolloutCanary`、`promoteRollout`、`rollbackRollout`。 |
| 课程 UC3 历史场次复盘 | 后端 5 项通过；无头 Edge 流程 `UI_E2E_OK checks=23 screenshots=1`，控制台错误、运行时异常、失败请求均为 0；证据 `_evidence/forecast-review/ui-e2e.json` 与截图。 |
| 无头 Edge 回归 | 基础工作台 `UI_E2E_OK checks=42 screenshots=9`；调度游标、排队初态校正与受控删除控件 `UI_E2E_OK checks=24 screenshots=3`；O2 超警预警面板补拍 `UI_E2E_OK checks=47 screenshots=11`；失败请求均为 0。 |
| 企业微信通知 | 值班群机器人真实送达质控告警，端到端约 **0.417 秒**；证据 `_evidence/r8-wecom-latency/`。 |
| 本机双进程 HTTP | `pass=true`：四角色 RBAC、方案、起报/退回/签发/回放/更正、质控、监控、审计与通知全链路通过，通知 7 条全部投递。 |
| 备份恢复/重启 | `pass=true`：源与恢复后业务指纹一致，恢复后可读历史并新增业务，审计链 18 条、两库完整性通过。 |
| 容器 HTTP | 双服务 healthy；黄金路径、受控删除、自动调度与游标推进、排队初态校正脚本均 `pass=true`；GitHub Actions 容器作业通过。 |
| 总结报告 v4.2 | **105 页**、9 章 + 参考文献 + 附录 A–F、57 个编号表题（含布局表共 64 张）、27 张内嵌图、目录 75/75、PDF 书签 133 条、9 种字体全部嵌入；`tools/check_report_v4.py` **52/52 PASS**。 |

四场冻结回归：

| 场次 | 当前 DC | 冻结参考 DC | RMSE（m³/s） | 判定 |
|---|---:|---:|---:|---|
| event1 | 0.99973309 | 0.99973805 | 1.227 | PASS |
| event2 | 0.99838818 | 0.99838771 | 9.158 | PASS |
| event3 | 0.99971539 | 0.99973017 | 3.094 | PASS |
| event4（独立检验） | 0.99906088 | 0.99905639 | 3.488 | PASS |

**验证边界。** 自动化测试以 `TestClient`、临时 SQLite 与单元测试为主，不能替代生产环境验收。无头 Edge 覆盖基础工作台、调度/初态/删除控件与课程 UC3 对比和导出流程，未覆盖键盘、窄屏、完整可访问性与完整响应式。参数集登记、灰度/晋升/回滚为后端 API、自动化与管理员 API 演示，未新增浏览器界面；模型代码/结构不可运行期登记，灰度仅针对同模型下参数集版本按任务分桶，不提供分布式路由、模型结构灰度或蓝绿实例。非功能验证保留本机回环压测读数（5 次单场延迟 137–187 ms，均值 149 ms、p95 158 ms，并发 5/5，墙钟 500 ms，RSS 41 MB），不表述为生产 SLA；99.9% 可用率、5 年审计保留与整点数据 10 分钟内自动入库移出验收范围。系统面向单机 SQLite / Docker 演示部署，不提供生产 TLS/反向代理、多节点高可用、分布式调度、异地灾备、定时备份、跨浏览器矩阵、安全渗透或短信/政务网关联调（企业微信群机器人已接入）。详细方法、证据与限制见[测试报告](docs/测试报告.md)。

## 5. 文档与交付物

| 文档 | 内容 |
|---|---|
| [总结报告 v4.2（PDF）](report/青河流域洪水预报系统（二期）总结报告_v4.2.pdf) / [DOCX](report/青河流域洪水预报系统（二期）总结报告_v4.2.docx) | 报告说明、项目过程与团队分工、数值基础、需求分析、系统设计、系统实现、测试与验证、课程要求对照、总结与展望（附录 A–F）。 |
| [交付与验收记录](docs/DELIVERY.md) | 最终范围、关键指标、验证证据、封版状态与已知边界。 |
| [软件需求规格说明](docs/SRS.md) | 课程 UC1–UC5、FR-01–FR-28、E-01–E-04、NFR-01–NFR-06 与追溯矩阵。 |
| [总体架构](docs/architecture.md) | 分层架构、两进程部署、领域服务、参数灰度与只读复盘链路。 |
| [领域模型](docs/domain-model.md) | 27 张应用库表（含 28 个不可变触发器）、实体关系、状态机与业务不变量。 |
| [测试报告](docs/测试报告.md) | 验证环境、命令、自动化/回归/端到端结果、证据与残余风险。 |
| [运行手册](docs/RUNBOOK.md) | 本机与容器启动、配置、日常操作、调度、初态校正、参数登记与灰度/回滚、复盘导出、故障处理与备份恢复。 |
| [架构决策记录](docs/adr/0001-modular-monolith-and-model-service.md) | ADR 0001–0005：模块化单体、SQLite 事务审计、契约信任边界、冻结参数与回放、可靠性与质量门禁。 |
| [贡献指南](CONTRIBUTING.md) | 分支与提交、领域事实约束、提交前验证与文档规范。 |

工程图由 [tools/generate_diagrams.py](tools/generate_diagrams.py) 生成：[总体架构](docs/diagrams/architecture.png)、[业务流程](docs/diagrams/business-flow.png)与[实体关系图](docs/diagrams/er.png)。总结报告由 [tools/build_report_v4.py](tools/build_report_v4.py) 生成，报告插图由 [tools/build_report_figures_v42.py](tools/build_report_figures_v42.py) 重绘/生成，[tools/check_report_v4.py](tools/check_report_v4.py) 核验；构建日志见 `report/build/v42-build.log` 与 `v42-report-check.log`。

运行验证的日志、结果 JSON 与截图保存在 [`_evidence/`](_evidence/README.md) 和 `report/build/`。

## 6. 仓库结构

```text
qinghe-forecast/
  README.md                 项目总览与成果
  docs/                     需求、总体架构、领域模型、测试报告、运行手册、交付记录、ADR 与设计图
  report/                   总结报告 v4.2（DOCX/PDF）与构建核验日志（含 v4.0/v4.1 历史版本）
  src/xaj/                  新安江数值内核、输入验证与评价指标
  src/qinghe/               模型服务、应用 API、领域服务、存储、调度与可观测性
  web/index.html            原生浏览器工作台
  openapi.yaml              OpenAPI 3.1 契约
  configs/                  参数方案与质控配置
  data/golden/              冻结黄金资料与指纹
  tests/                    单元、集成、契约、水均衡与回归测试
  scripts/                  HTTP、无头 Edge 与备份恢复验证脚本
  tools/                    契约、文档、图表与报告工具
  _evidence/                原始运行证据与索引
  Dockerfile, compose.yaml  容器部署定义
  .github/workflows/ci.yml  GitHub Actions 持续集成
```

## 7. 安全与使用说明

本仓库默认使用回环端口与本地演示账号，可通过环境变量提供引导口令。公开部署前必须替换为高强度随机凭据，并按[运行手册](docs/RUNBOOK.md)补充 TLS、网络隔离、账号管理、外部日志轮转与正式备份策略。不要提交 `.env`、真实凭据、本地数据库或用户数据；日志不记录口令、令牌与认证头。重置演示环境时，停止服务后删除本地 `var/` 并重新设置引导口令即可重建。

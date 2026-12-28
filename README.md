# 青河流域洪水预报系统（二期）

青河流域洪水预报系统把新安江水文模型封装为可查询、可预报、可复核、可签发、可审计的防汛业务应用。系统覆盖从资料导入到正式产品与审计追溯的完整闭环：**资料入库与质控 → 方案与版本治理 → 手工/自动调度预报 → 复核签发与更正 → 通知、监控和审计**。

本仓库包含数值内核、独立模型服务、业务应用、浏览器工作台、OpenAPI 契约、容器部署、自动化测试与工程文档。代码与 [OpenAPI 契约](openapi.yaml) 版本为 `0.2.0`；唯一的随仓库分发报告是 [总结报告 v2.3](report/青河流域洪水预报系统（二期）总结报告_v2.3.pdf)。

## 1. 项目成果

| 成果 | 交付内容 |
|---|---|
| 可审计的业务闭环 | 资料与质控告警、不可变输入快照、异步预报、值班长复核/签发/显式更正、通知 outbox、运行监控与哈希链审计贯通一体。 |
| 独立可信的数值链路 | `src/xaj/` 实现三水源新安江模型；独立 `model-service` 负责计算并持有自己的 SQLite 作业库，应用只通过受令牌保护的 HTTP 调用，不直接写模型库。 |
| 可治理的模型与方案 | 参数集/模型版本只读登记，方案按修订留痕；支持手工、每日、汛期三种调度，支持排队期初态校正，以及保留历史的管理员受控删除。 |
| 历史复盘 | 成功预报可导出误差分析 CSV（汇总指标与逐时段误差，与详情同源同值）；支持任选两份成功预报（或原预报与其回放）按时段对比指标与过程线；导出与对比均为只读，不重算模型、不改写原预报。 |
| 产品与证据不可变 | 签发产品冻结为只读 JSON 与摘要，更正形成可追溯的线性链；审计只追加并哈希串联，原始资料、快照、指标与墓碑均受数据库约束保护。 |
| 完整工作台与运维能力 | 原生 HTML/JS 工作台覆盖登录、资料、方案、预报、产品、质控、监控、审计与治理操作；提供健康检查、结构化 JSONL 日志、通知投递、单机备份恢复/重启演练和 Docker Compose 部署。 |
| 可验证的工程质量 | 87 项测试（含 43 个子测试）通过、分支覆盖率门槛 ≥80%（最近归档读数 84%）、四场冻结回归 4/4 通过，并完成本机双进程 HTTP、无头 Edge、备份恢复与容器 HTTP 验证。 |

**权限与信任边界。** `forecaster` 负责起报与回放；`chief` 负责退回、签发、更正及排队初态校正；`admin` 负责方案配置、生命周期、受控删除、审计与监控；`inspector` 负责质控告警确认并查看监控。所有入口均经服务端 RBAC 校验。模型请求只携带版本引用、输入数组、初态与幂等键，不接收原始可调参数、用户身份或数据库连接。

**课程范围对照。** 必做 **M1 数据入库与质控、M2 预报流水线、M3 结果管理、M4 方案管理、M5 留痕**全部实现；选做 **O4 基础工作台**已交付。选做 O1 实时校正、O2 超警自动判别并通知、O3 集合预报未实现。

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
- **事实只追加、不回写。** 快照、过程线、指标、正式产品、修订、幂等响应与删除墓碑均有不可改写约束；更正和回放创建新事实，不覆盖历史。
- **单机完整运行。** SQLite WAL 与进程内后台线程承载完整演示和课程验收，不依赖外部消息队列或数据库集群。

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
| 自动化测试 | `pytest`：**87 passed、43 subtests passed**（含新增 UC3 复盘导出与对比 5 项），无失败或跳过 |
| 分支覆盖率 | 门槛 ≥80%；最近归档读数 **84%**（3267 statements / 435 missed / 856 branches / 173 partial），新增 UC3 用例后本次环境未重测 |
| 数值回归 | 四场冻结洪水 **4/4 PASS**，最大 DC 降幅 `1.478e-5`，门限为单场不超过 `0.01` |
| 静态与契约 | Ruff 全部通过；OpenAPI 轻量检查通过：**34 operations / 12 app_writes / 75 schemas / 287 refs** |
| 总结报告 v2.3 | **29 页**，目录 44/44、关键锚点 41 个、29/29 页可抽取文本，报告结构与字体检查通过 |
| 本机双进程 HTTP | `pass=true`；四角色 RBAC、方案、起报/退回/签发/回放/更正、质控、监控、审计与通知全链路通过，通知 7 条全部投递 |
| 无头 Edge 基础 UI | **42/42** 项、9 张截图，控制台错误、运行时异常、失败请求均为 0 |
| 单机备份恢复/重启 | `pass=true`；源/快照业务指纹一致，恢复后可读历史并新增业务，审计链 18 条、两库完整性通过 |
| 本地 Docker 容器 HTTP | 双服务 healthy；黄金路径、管理员受控删除、真实调度与游标推进、排队初态校正脚本均 `pass=true` |

四场冻结回归结果：

| 场次 | 当前 DC | 冻结参考 DC | RMSE（m³/s） | 判定 |
|---|---:|---:|---:|---|
| event1 | 0.99973309 | 0.99973805 | 1.227 | PASS |
| event2 | 0.99838818 | 0.99838771 | 9.158 | PASS |
| event3 | 0.99971539 | 0.99973017 | 3.094 | PASS |
| event4（独立检验） | 0.99906088 | 0.99905639 | 3.488 | PASS |

**验证边界。** 自动化测试以 `TestClient`、临时 SQLite 与单元测试为主，不能替代真实浏览器、容量压测或生产环境验收。无头 Edge 的 42/42 覆盖基础业务路径，未点击新增的调度、初态校正或删除控件；这些能力已有后端自动化、容器 HTTP 与服务级验证，但尚无新增控件的真实浏览器点击、可访问性或完整响应式证据。当前结论来自本机与本地 Docker 实测，不表述为远端托管 CI 重新通过。系统面向单机演示：不提供生产 TLS/反向代理、多节点高可用、分布式调度、异地灾备、自动定时备份、跨浏览器矩阵、安全渗透或第三方通知实网联调。详细方法、证据与限制见[测试报告](docs/测试报告.md)。

## 5. 文档与交付物

| 文档 | 内容 |
|---|---|
| [总结报告 v2.3（PDF）](report/青河流域洪水预报系统（二期）总结报告_v2.3.pdf) / [DOCX](report/青河流域洪水预报系统（二期）总结报告_v2.3.docx) | 数值基础、需求、领域模型、系统架构、交付成果与验证、课程要求对照与后续路线；对照课程 M1–M5 与 O1–O4。 |
| [软件需求规格说明](docs/SRS.md) | 角色、功能与非功能需求、数据与接口约束、需求追踪及边界。 |
| [总体架构](docs/architecture.md) | 五层逻辑架构、两进程部署、关键机制与技术选型。 |
| [领域模型](docs/domain-model.md) | 23 张应用库表、实体关系、状态机与 12 条核心业务不变量。 |
| [测试与交付验证报告](docs/测试报告.md) | 验证范围、环境、命令、自动化/回归/端到端结果与残余风险。 |
| [运行手册](docs/RUNBOOK.md) | 本机与容器启动、配置、日常操作、调度、初态校正、故障处理与备份恢复。 |
| [架构决策记录](docs/adr/0001-modular-monolith-and-model-service.md) | ADR 0001–0005：模块化单体、SQLite 事务审计、契约信任边界、冻结参数与回放、可靠性与质量门禁。 |
| [贡献指南](CONTRIBUTING.md) | 分支与提交、不可破坏的领域事实、提交前验证与文档写作规范。 |

工程图由 [tools/generate_diagrams.py](tools/generate_diagrams.py) 生成，包括[总体架构](docs/diagrams/architecture.png)、[业务流程](docs/diagrams/business-flow.png)与[实体关系图](docs/diagrams/er.png)。报告 DOCX 可由 [tools/build_report_v23.py](tools/build_report_v23.py) 重建，PDF 核验由 [tools/check_report_v23.py](tools/check_report_v23.py) 完成。

运行验证的原始日志、结果 JSON 与截图保存在 [`_evidence/`](_evidence/README.md)，主要入口为[运行验证证据](_evidence/post-delivery-revalidation/README.md)。原始证据保留机器生成的现场字段，作为可复核附件，不改变本页与现行工程文档所描述的最终系统行为。

## 6. 仓库结构

```text
qinghe-forecast/
  README.md                 项目总览与成果
  docs/                     需求、架构、领域模型、测试报告、运行手册、ADR 与设计图
  report/                   总结报告 v2.3（DOCX/PDF）与构建核验记录
  src/xaj/                  新安江数值内核、输入验证与评价指标
  src/qinghe/               模型服务、应用 API、领域服务、存储、调度与可观测性
  web/index.html            原生浏览器工作台
  openapi.yaml              OpenAPI 3.1 契约（0.2.0）
  configs/                  参数方案与质控配置
  data/golden/              冻结黄金资料与指纹
  tests/                    单元、集成、契约、水均衡与回归测试
  scripts/                  HTTP、无头 Edge 与备份恢复验证脚本
  tools/                    契约、文档、图表与报告生成/检查工具
  _evidence/                原始运行证据与索引
  Dockerfile, compose.yaml  容器部署定义
  .github/workflows/ci.yml  GitHub Actions 持续集成
```

## 7. 安全与使用说明

本仓库默认使用回环端口与本地演示账号，可通过环境变量提供引导口令。公开部署前必须替换为高强度随机凭据，并按[运行手册](docs/RUNBOOK.md)补充 TLS、网络隔离、账号管理、外部日志轮转与正式备份策略。不要提交 `.env`、真实凭据、本地数据库或用户数据；日志不记录口令、令牌与认证头。需要重置演示环境时，停止服务后删除本地 `var/` 并重新设置引导口令即可重建。

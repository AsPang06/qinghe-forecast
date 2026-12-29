# 青河流域洪水预报系统（二期）总体架构

> 文档编号 QH-ARC-001　|　版本 **v1.1**　|　状态：已实施；验证范围与限制见[测试报告](测试报告.md)。
>
> 相关文档：[SRS](SRS.md)、[领域模型](domain-model.md)、[运行手册](RUNBOOK.md)、[架构决策记录](adr/0001-modular-monolith-and-model-service.md)、[OpenAPI](../openapi.yaml)。
> 配套图：[五层架构](diagrams/architecture.png)、[业务流程](diagrams/business-flow.png)、[领域实体关系](diagrams/er.png)。图由 `tools/generate_diagrams.py` 生成。

## 1. 架构目标与已交付范围

系统把新安江水文模型封装为可审计的流域洪水预报业务应用。设计目标是：**数值计算与业务治理分离；业务事实先持久化再推进异步步骤；关键记录不可变且可追溯；单机也能完整演示课程要求的资料、预报、产品、方案与留痕闭环。**

当前仓库已实现：资料与质控、模型版本与方案治理、参数集新版本运行期追加登记、按方案的参数集版本灰度/晋升/回滚、异步预报及有界重试、每日/汛期自动调度、排队期初态校正、历史场次回放与误差统计、两条成功预报只读对比、逐时段 CSV 与误差分析 CSV 导出、复核退回、签发与更正、业务事件消息通知、审计、方案受控删除、浏览器工作台（含对比区与两类导出按钮；R4 仅后端 API）、契约、容器定义及单机备份恢复脚本。选做 O1 实时校正、O3 集合预报未实现；O2 预警推送（超警自动判别 + 消息通知）仅业务事件消息通知已实现，超警自动判别未实现；O4 Web 界面（基础工作台）已交付。业务范围、统一编号与验收口径以 [SRS](SRS.md)（UC1–UC5、FR、E、NFR）为准。

**明确边界：** 这是单进程应用 + 独立模型服务的单机课程交付架构。它使用 SQLite、进程内后台线程和文件日志，不提供多节点高可用、分布式任务队列、跨实例调度锁、在线灾备或生产 SLA。Docker 定义和 CI 工作流是可复用的工程资产；本机自动化、无头 Edge、备份恢复与本地 Docker 的实测结果和未覆盖边界见[测试报告](测试报告.md)。

## 2. 五层逻辑架构

| 层 | 职责 | 主要实现位置 |
|---|---|---|
| L1 展示层 | 浏览器登录、资料/方案/预报/产品/质控/监控/审计工作台与图表，含历史场次回放、只读对比区与“导出 CSV”“导出误差分析 CSV”按钮；只调用 HTTP API，不直连数据库或模型 | `web/index.html`，由 App 挂载于 `/ui/` |
| L2 接口与用例入口层 | FastAPI 路由、Pydantic 请求/响应契约、Bearer 会话、RBAC、幂等键、请求编号、统一错误信封 | `src/qinghe/api.py`、`errors.py`、`security.py` |
| L3 业务服务层 | 预报与回放、只读对比与误差分析导出、参数集版本登记与灰度/晋升/回滚、方案生命周期、质控、产品签发/更正、排队初态校正、调度判定、审计与监控编排 | `src/qinghe/forecasting.py`、`registry.py`、`rollout.py`、`governance.py`、`products.py`、`qc.py`、`adjustments.py`、`scheduler.py`、`golden.py` |
| L4 数据与版本层 | SQLite 模式、事务、外键、部分唯一索引、不可变触发器；启动参数注册表、运行期参数集 YAML 校验、黄金资料加载校验 | `src/qinghe/storage.py`、`config.py`、`registry.py`、`rollout.py`、`data/golden/`、`configs/` |
| L5 接入与运行适配层 | 模型服务 HTTP 客户端/服务端和作业库；后台预报、运维、调度线程；通知投递与外部 webhook；JSONL 观测 | `src/qinghe/forecast_worker.py`、`operations_worker.py`、`model_service.py`、`notifications.py`、`observability.py`、`settings.py` |

`src/xaj/` 是不依赖 FastAPI 或 SQLite 的纯数值内核：模型前向、参数约束、输入校验和评价指标。L2 不实现数值步骤，L3 不依赖 HTTP 框架对象；已登记参数集的权威 YAML 原文由 `param_set_artifacts` 保管，运行期追加登记前经与启动注册表相同的解析/16 参数校验，模型进程不接触业务库、用户身份或签发规则。

## 3. 部署单元、调用方向与信任边界

```text
浏览器 / API 客户端
    │  HTTP（本机回环；Bear er 会话、Idempotency-Key）
    ▼
App 进程  python -m qinghe.api   :8000
    ├─ L1 静态工作台 /ui/、L2 /api/v1/*、/health
    ├─ L3/L4 业务服务 + SQLite 应用库（WAL）
    └─ 进程内线程：ForecastWorker、OperationsWorker、ScheduleWorker
            │  HTTP + X-Internal-Token（JSON），仅限受控模型用例
            ▼
Model 进程  python -m qinghe.model_service   :8001
    └─ 作业库（独立 SQLite）+ xaj 引擎 + asyncio 队列/工作协程
```

- **原生运行**默认两个 uvicorn 进程分别监听 `127.0.0.1:8000` 与 `127.0.0.1:8001`，SQLite 与日志位于 `var/` 及相邻 `logs/`。启动参数与配置项见 [RUNBOOK](RUNBOOK.md)。
- **容器运行**由 `compose.yaml` 定义 `backend` 与 `model-service` 两个服务，镜像来自同一 `Dockerfile`：非 root 用户、只读根文件系统、`tmpfs`、`cap_drop: ALL`、`no-new-privileges`、独立命名卷与健康检查；App 端口默认只发布到宿主机回环。容器内两个服务共享环境中的 `QINGHE_INTERNAL_TOKEN`，但各自只读写自己的作业库/业务库。卷被删除即丢失相应演示数据。
- **进程内后台线程**：`api.py` 的应用生命周期按配置启动预报 worker、运维 worker 和调度 worker。`ScheduleWorker` 到期只创建 `queued` 预报与调度槽位，不直接算模型；`ForecastWorker` 独立认领并执行任务。应用进程退出后，重启由 SQLite 中未完成的任务、调度游标和通知状态继续推进。当前不支持多副本竞争认领。
- **模型调用边界**：应用经预报 worker 构造含冻结版本引用、输入数组、七状态初态和幂等键的请求；`model_service.py` 将从应用库只读查到的已登记参数集 YAML 原文与 SHA-256 放入请求。模型服务校验内部令牌、严格请求结构及参数引用，并校验 YAML 与登记 SHA-256 一致后，将作业持久化到自己的 `model_jobs` 并异步计算。模型服务不接收可调原始参数、用户凭据或业务数据库路径；应用不直接写模型作业库。业务幂等键、模型调用幂等键与结果冻结分属两侧职责。
- **浏览器边界**：前端仅通过 `/api/v1/*` 与 `/health` 交互，不持有内部令牌，不直连模型端口或数据库；模型服务默认只暴露在本机或 Compose 内部网络。演示口令、引导账号和默认回环端口只适用于本机/隔离教学环境。

## 4. 关键机制

### 4.1 先持久化、后异步执行

预报员提交预报或回放时，服务验证角色、方案状态、输入与参数引用，先在同一事务中冻结不可变 `input_snapshots` 与预报任务（`queued`）、写入请求审计并保存幂等响应，然后才返回。worker 原子认领为 `running`，成功后保存过程线、指标、末态与 `succeeded`，不可重试或耗尽则记录 `failed` 与脱敏错误。失败任务不产生产品，也不原地复活；人工恢复使用新的起报/回放请求。

### 4.2 业务事务、幂等与不可变记录

所有状态变更在 SQLite 事务中经 `BEGIN IMMEDIATE` 与约束检查完成；业务写接口要求 `Idempotency-Key`，相同调用者、作用域与键在同载荷下返回首次结果，不同载荷返回冲突。方案当前行、修订快照、输入快照、预报点/指标、产品、通知、已登记参数集与灰度分配、不可变幂等响应与删除墓碑分别有不可更改的触发器或追加式写入；删除业务记录采用墓碑而非物理删除。`audit_logs` 追加写入并以 `prev_hash`、`entry_hash` 串联，同业务事务写入关键动作。外键、复合检查、状态约束、单活动方案/单更正后继以及单活动灰度、灰度分配唯一性的部分唯一索引由数据库强制，不能只靠界面校验。

### 4.3 预报、重试与结果冻结

`ForecastWorker` 轮询持久化任务并调用模型服务；模型调用有界重试仅针对明确标记为可重试的瞬态失败（模型不可达、超时、暂不可判定作业状态等），每次尝试前持久推进尝试计数与幂等键后缀，停止或达上限即终态 `failed`。输入校验、权限、令牌缺失、快照/结果非法等立即失败。成功预报固定保存模型版本、参数集版本与 YAML 指纹及过程线。R4 新增在提交预报事务中解析方案进行中的 `canary` 灰度：按 `SHA-256(rollout_id + ":" + forecast_id)` 稳定分桶，`bucket < canary_percent` 的 `canary` 组把目标参数集版本与 YAML SHA-256 冻结到预报行，否则 `control` 组沿用方案当前绑定版本；两组都写入不可变的 `forecast_rollout_assignments`（含 `cohort` 与 `bucket`），历史预报及产品不变。模型服务执行时对运行期登记版本读取 `param_set_artifacts` 中的 YAML 原文并核对冻结 SHA-256，之后才交给纯数值内核；内置磁盘参数集按只读文件校验，携带 YAML/SHA 时同样核对。`forecast_metrics` 保存核对指标与缺测原因，不以界面计算替代。记录观测的评分指标按口径可缺省，不用 0 伪造缺测。模型以不透水面积产流同时从蓄量扣减的方式满足水量守恒，并保持冻结 CSV、16 个参数、参考 DC 口径与事件划分不变。

### 4.4 资料质控与产品治理

资料入库事实与原始观测保持只读语义；`qc_alerts` 记录缺测、负值、时间回退、间隔异常、范围/模式问题及 P1/P2 严重度，巡检员可确认并留痕。同一批次仍存在 `open` 的 P1 告警时，新预报被拒绝；告警确认/关闭不修改原始观测。已签发产品只读；修订必须由值班长基于另一份新的成功草稿显式更正，旧产品不变且至多一个链尾后继。系统不提供撤回/作废产品或修改冻结参数集的接口。

### 4.5 方案治理、调度与初态校正

方案由管理员登记、激活、停用或按修订回滚；同一流域至多一个活动方案。手工方案不得携带自动调度定义；`daily` 与 `flood_season` 由 `ScheduleWorker` 按 `Asia/Shanghai` 本地时刻推进，滚动段仅在上一段成功后以其末态继续，前序待执行为等待、失败为 `blocked`、输入耗尽为 `exhausted`。`custom` 只存在于数据库兼容检查约束，当前 API 仅接受 `manual`、`daily`、`flood_season`。值班长仅可在 `queued` 阶段校正七状态初态：写入新的不可变快照与新旧引用，原快照保留，旧值/新值/原因/审批人进入校正表与审计；认领后的任务不可改初态。方案删除只有管理员可执行，活动方案或已有预报/调度引用的方案返回冲突；成功写墓碑、审计并保留历史行。

### 4.6 可观测性、通知与运维

`access.jsonl` 按请求追加记录方法、路由、状态、耗时与请求编号，不记录查询串、认证头、Cookie、载荷或令牌；`model-calls.jsonl` 按预报与尝试记录模型调用结果，便于和 `forecast_id` 关联。`/health` 汇总数据库、参数注册表、模型服务与通知投递状态，并给出当前进程的 runtime 与最近 500 个请求样本统计；它是进程内诊断快照，重启清零，不是持久 APM 或容量 SLA。业务日统计另由受 RBAC 约束的监控查询提供。

通知采用应用库内 outbox 式记录加本地 JSONL 日志；配置 webhook 后才尝试外部投递，投递失败不影响已提交业务事务，由运维线程按策略重试并反映在健康/通知状态中。企业微信群机器人 webhook 已完成真实值班群告警与端到端时延演练（归档证据见 `_evidence/r8-wecom-latency/`）；短信、政务网关等其他第三方渠道未做生产联调。仓库提供静默来源的单机备份恢复/重启演练脚本，前置为临时目录与已有 HTTP 冒烟结果，详见 RUNBOOK；它不是在线高并发备份或灾备认证。

### 4.7 只读复盘：对比与误差分析导出

复盘链路复用既有成功预报事实，不新建实体或任务：`GET /api/v1/forecasts/{forecast_id}/export`（`getForecastExport`，逐时段 CSV）、`GET /api/v1/forecasts/compare`（`compareForecasts`）与 `GET /api/v1/forecasts/{forecast_id}/error-analysis`（`getForecastErrorAnalysis`，误差分析 CSV）。对比要求两条预报均为 `succeeded`、时间轴时段长度与 `timestamp` 一致、观测基线一致，否则以 `409`（`forecast_not_succeeded`、`timeline_mismatch`、`observed_baseline_mismatch`、`same_forecast`）拒绝；差值按 `other − base` 保留 6 位小数。误差分析 CSV 前半为逐时段观测/模拟/残差（缺测留空），空行后为 `metric,value` 汇总与 `na_reason`。对比与导出对四个已登录角色只读开放，不写业务表、不追加审计、不产生产品，因此不进入异步 worker 或模型服务。契约新增 `ForecastComparison`、`ForecastComparisonSide`、`ForecastComparisonPoint`、`MetricDeltas` 四个 schema（当前 42 operations / 17 app_writes / 84 schemas / 348 refs）。

### 4.8 R4：参数集版本登记、灰度与回滚

运行期登记仅面向 `admin`：`POST /api/v1/param-sets` 接收完整只读 YAML 文本（`yaml_text`）与原因 `reason`（2–500 字符），要求 `Idempotency-Key`，服务端解析并校验 16 个参数、名称/版本格式（SemVer）、数值合法性与 SHA-256；同键同载荷幂等返回首次登记结果，同键异载荷返回 `409 IDEMPOTENCY_KEY_REUSED`，只要 `(name, version)` 已存在即返回 `409 VERSION_CONFLICT`（同名新版本可追加）。原文入库 `param_set_artifacts`、参数指纹入库 `param_sets`，两者均无状态字段且不可改删，审计写 `PARAM_SET_REGISTERED`。启动引导登记仍读 Git 内 `configs/` 的权威 YAML，两者共用同一校验路径；模型代码/结构（`model_versions`）只在启动时登记，运行期接口不接受模型代码或结构注册。

灰度仅允许对**活动方案**的已登记目标参数集版本发起：`POST /api/v1/schemes/{scheme_id}/rollouts` 创建 `version_rollouts` 记录（状态 `canary`、`canary_percent` 1–99 整数），并冻结基线/目标的模型与参数集绑定及 YAML 指纹；同一方案已有 `canary` 灰度时返回 `409 STATE_CONFLICT`（数据库部分唯一索引 `ux_version_rollouts_one_canary` 兜底）。`POST /api/v1/rollouts/{rollout_id}/canary` 调整 `canary_percent`（仅 `canary` 状态、新比例必须不同）；`POST /api/v1/rollouts/{rollout_id}/promote` 把方案绑定切到目标模型/参数集版本、生成新方案修订并将灰度置 `promoted`；`POST /api/v1/rollouts/{rollout_id}/rollback` 在仍处 `canary` 时只终止灰度且不改方案绑定（`binding_changed=false`），在已 `promoted` 时把方案绑定恢复为基线并生成新修订，然后将灰度置 `rolled_back`。晋升与回滚为一次性终态，新幂等键再次操作返回 `409 STATE_CONFLICT`。方案停用，或方案被同流域新激活/新回滚取代时，原方案上仍为 `canary` 的灰度不会保留：`_abort_open_rollouts` 自动将其置 `rolled_back` 并写 `automatic=true` 的审计；已有灰度历史的方案不可受控删除。所有写操作仅 `admin` 可用、使用幂等键并追加审计（`ROLLOUT_STARTED`、`ROLLOUT_PERCENT_CHANGED`、`ROLLOUT_PROMOTED`、`ROLLOUT_ROLLED_BACK`，自动终止同样写 `ROLLOUT_ROLLED_BACK`）。

分桶使用 `SHA-256(rollout_id + ":" + forecast_id)` 前 4 字节按大端转整数后 `mod 100`：`bucket < canary_percent` 为 `canary` 组（命中目标版本），否则为 `control` 组（使用方案当前绑定版本）；两类分配都写入不可改删的 `forecast_rollout_assignments`（`bucket`、`cohort`），预报行同时冻结命中的模型/参数集版本与 YAML 指纹，重试/恢复不重新分桶；晋升、回滚或调整比例不追溯改变历史预报及产品。运行期登记版本的 YAML 与 SHA-256 在预报提交时写入受保护的任务载荷，模型服务再次校验哈希、名称、版本并加载计算；内置磁盘参数集在不携带 YAML/SHA 时仍按只读文件校验，携带时同样校验。查询接口 `GET /api/v1/param-sets`、`GET /api/v1/param-sets/{name}/{version}` 仅 `admin` 可读，`GET /api/v1/schemes/{scheme_id}/rollouts`、`GET /api/v1/rollouts`、`GET /api/v1/rollouts/{rollout_id}` 对四个已登录角色只读开放。该灰度是**单机任务级参数集版本分配**，不提供实例级流量权重、分布式发布或 UI 控件；测试与验证范围见[测试报告](测试报告.md)。

## 5. 技术选型与理由

| 主题 | 当前选型 | 理由与代价 |
|---|---|---|
| 应用形态 | Python 3.14.8 模块化单体 + 独立模型服务 | 课程交付强调业务一致性与可审计，单体事务足够且易演示；模型隔离出独立信任边界和作业库，避免业务请求直接调数值函数。代价是部署两个进程而非微服务化所有职责。 |
| Web 框架/契约 | FastAPI、Pydantic、OpenAPI 3.1（`info.version` 0.2.0；42 operations / 17 app_writes / 84 schemas / 348 refs） | 类型化请求响应、自动文档、角色矩阵可被轻量静态检查；对比导出、参数集登记与灰度操作已纳入契约。契约检查不是对运行时全量响应或外部验证器兼容性的证明。 |
| 持久化 | SQLite WAL、外键、触发器、部分唯一索引 | 单机零外部依赖、事务边界清晰，足以承载演示并发与审计。单写者、单实例限制明确，不适用于多副本横向扩展。 |
| 数值与参数 | `src/xaj/` 纯 Python 内核；YAML 参数集与黄金资料纳入 Git 并指纹冻结 | 参数不可由界面任意改写，结果可回放、可比较；回归门禁证明冻结数据上的保持，不保证新流域泛化。 |
| 前端与图 | 原生 HTML/CSS/JS、ECharts（离线或本地依赖，以 `web/` 为准）；Python 生成静态 PNG 图 | 无前端构建链即可演示；图表来自同一图源脚本，避免文档内嵌过时截图。构建与校验工具在 `tools/`。 |
| 部署与质量 | Docker 多阶段/非 root 定义、Compose、GitHub Actions；pytest/coverage/Ruff/回归/契约/报告/文档检查 | 用可执行门禁约束交付；本机实测与本地 Docker 验证的范围见测试报告。工具链与锁定版本见 `requirements*.txt`、工作流与测试报告。 |

## 6. 代码与交付物映射

| 路径 | 内容 |
|---|---|
| `src/xaj/` | 模型、参数、校验与指标 |
| `src/qinghe/` | API、模型服务、领域服务、存储、worker、调度、通知、观测与配置 |
| `web/` | 原生工作台 |
| `configs/`、`data/golden/` | 参数/质控配置与冻结资料 |
| `tests/`、`scripts/`、`tools/` | 自动化测试、端到端/恢复演练、契约/图表/报告检查 |
| `docs/`、`report/`、`openapi.yaml` | 现行文档、现行分发报告 v4.0（[PDF](../report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf) / DOCX 同名 `.docx`)与契约；归档 v2.2/v2.3/v3.0 保留在 `report/` 仅作历史；`_evidence/`（含 `forecast-review/`）、`report/build/` 保存验证证据与核验记录 |
| `Dockerfile`、`compose.yaml`、`.github/workflows/ci.yml` | 容器与持续集成定义 |

架构决策的理由和取舍见 [ADR 0001–0005](adr/0001-modular-monolith-and-model-service.md)；实体、关系与状态机见[领域模型](domain-model.md)。现行文档描述当前已实施的系统；验证结果与边界见[测试报告](测试报告.md)，原始运行记录见 [`_evidence/`](../_evidence/README.md)。

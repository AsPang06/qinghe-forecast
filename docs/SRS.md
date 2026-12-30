# 青河流域洪水预报系统（二期）软件需求规格说明

> 文档编号：QH-SRS-001　|　版本：v1.3　|　状态：现行
>
> 本文定义系统的功能、非功能、数据与接口约束。设计实现见[总体架构](architecture.md)与[领域模型](domain-model.md)；测试与验证边界见[测试报告](测试报告.md)；交付结论见[交付说明](DELIVERY.md)；现行总结报告见[总结报告 v4.0](../report/青河流域洪水预报系统（二期）总结报告_v4.0.pdf)；证据索引见[_evidence/README.md](../_evidence/README.md)。
>
> **编号口径：** `UC1`–`UC5` 表示课件 p11 场景；`M1`–`M5` 表示课件 p44 必做功能；`O1`–`O4` 表示课件选做功能；项目扩展能力用 `E-xx`，功能需求用 `FR-xx`，非功能需求用 `NFR-xx`。
>
> **验证口径（2026-12-30）：** pytest 109 passed、60 subtests passed、0 failed、0 skipped；Ruff 通过；OpenAPI 0.2.0 共 44 operations / 18 app_writes / 88 schemas / 365 refs；分支综合覆盖率 86%（`--fail-under=80` 通过）；无头 Edge 基础工作台 42 项检查 / 9 张截图、课程 UC3 历史场次复盘 23 项 / 1 张、自动调度与初态校正等控件 24 项 / 3 张；四场冻结回归 4/4 通过。

## 1. 引言

### 1.1 目的与范围

本系统在虚拟教学流域“青河流域”上，将新安江水文模型建成可查询、可预报、可复核、可签发、可复盘、可审计的洪水预报业务应用。交付范围包括：资料接入与质控（范围/跳变规则与阈值可配置）、模型版本只读登记与参数集版本登记（启动登记 + 运行期追加登记只读 YAML）、参数集版本灰度/晋升/回滚、方案管理、手工与自动调度预报（监控滚动天数可配置）、排队期初态校正、历史场次回放、只读对比与误差分析导出、复核退回、签发与更正、事件通知、运行监控、审计留痕、受控删除、容器部署定义与单机备份恢复能力。

**不在范围：** 参数率定流程重做、真实遥测设备接入、真实短信或政务网关生产联调、集合预报、实时滚动校正、外部应急联动系统、运行期注册模型代码/结构、修改已登记版本的参数值或任意参数热更新、按模型版本或按实例的蓝绿/分布式路由。运行期仅允许登记新的不可变参数集版本并按灰度策略分配给新预报。所有示例与黄金资料为虚拟合成数据，高确定性系数（DC）只说明对冻结资料的可复现性，不构成真实防洪依据。

### 1.2 术语

| 术语 | 含义 |
|---|---|
| 事件 | 带初始状态的洪水场次；黄金资料包含 `event1`–`event4` 四场 |
| 参数集 / 模型版本 | 模型版本在启动时由只读清单登记并校验接口版本与代码指纹；参数集版本在启动时由只读 YAML 登记，或由 `admin` 在运行期提交完整 YAML 追加登记，登记时校验 16 个参数、名称/版本格式、文件完整性与 SHA-256；已登记版本不可更新/删除（`param_sets` 与 `param_set_artifacts` 无状态字段，触发器保护），新版本是独立不可变记录 |
| 方案 | 绑定流域、模型版本、参数集、调度模式与（可选）调度定义的业务配置；状态为 `draft`、`active` 或 `inactive`，每次状态变化产生不可变修订 |
| 预报快照 | 系统规范化并冻结的降雨、蒸发、初始状态、来源与摘要 |
| 预报任务 | 引用方案版本与输入快照的一次异步计算，状态为 `queued`、`running`、`succeeded` 或 `failed` |
| 预报草稿 / 产品 | 成功预报发布状态先为 `draft`，可退回为 `returned`；仅值班长签发生成不可变 `issued` 产品 |
| 回放 | 使用已有冻结快照与版本创建新计算并留存结果，不覆盖原预报或产品 |
| 精度等级 | 应用层按配置阈值对成功预报的确定性系数划分甲级/乙级/丙级/不及格，仅用于展示与接口字段，不改变模型计算或冻结评价指标 |
| 范围 / 跳变规则 | 对导入的逐时段观测值做阈值越界或相邻时段突变检查，命中后生成不可忽略的质控告警；阈值可按站点/列配置并有默认值 |
| 对比 | 对两条执行成功的预报做只读比较：逐时段模拟过程线与指标差值均为“对比预报 − 本预报”（`other − base`），保留 6 位小数 |
| 误差分析导出 | 对一条成功预报导出 CSV：第一段为逐时段误差（模拟 − 实测、绝对误差、相对误差百分比），第二段为指标汇总；不写库、不产生产品 |
| 调度游标 | 每日/汛期方案的下一到期窗口、数据源与执行状态，由调度 worker 推进 |
| 超警预警 | 预报成功时把模拟流量过程与配置的警戒/保证流量阈值比较，达到最高超阈值级别即写入 `flood_warnings` 并向通知箱投递；阈值见 `configs/warning/thresholds.yaml` |
| 受控删除 | 对未使用的非活动方案写入不可变墓碑并从普通读取路径隐藏，不物理清除历史 |
| 里程碑 1–4 | 项目四周实施周期的阶段称呼；不使用 `M` 字母，避免与课件必做功能 `M1`–`M5` 混淆 |

### 1.3 运行角色

| 角色 | 账号标识 | 职责与边界 |
|---|---|---|
| 预报员 | `forecaster` | 查询业务数据、提交预报与回放、只读对比与导出；不签发、退回、校正初态或管理方案 |
| 值班长 | `chief` | 退回草稿、首次签发、更正产品；校正排队预报初态；可查看一般业务数据与通知状态 |
| 管理员 | `admin` | 查看与登记参数集版本、查看审计与监控；管理方案（创建、激活、停用、回滚、受控删除）与参数集灰度（启动/调整比例/晋升/回滚）；不签发、退回、校正初态或确认告警 |
| 巡检员 | `inspector` | 查看资料、预报、产品、质控告警、对比与运行监控；唯一可确认质控告警的角色 |
| 模型服务 | 内部 HTTP | 受 App 调用执行数值计算；不签发、不改方案、不接收用户身份或原始可调参数 |

> 角色固定为 `admin` / `forecaster` / `chief` / `inspector` 四个，不存在其他角色别名；值守/值班长一律称 `chief`（值班长）。

### 1.4 统一编号规则

| 编号族 | 含义 | 说明 |
|---|---|---|
| `UC1`–`UC5` | 课件 p11 用例原义 | 只用于第 2 章用例视图，不再表示功能模块 |
| `FR-01`–`FR-28` | 功能需求 | 每条可追踪；标注对应课件 UC/M/O 或项目扩展；见第 3 章 |
| `E-01`–`E-04` | 项目扩展能力 | E-01 自动调度与游标/排队初态校正、E-02 监控健康检查审计与通知、E-03 受控删除未使用方案、E-04 认证会话与四角色最小权限；见第 4 章 |
| `NFR-01`–`NFR-06` | 非功能需求 | 与课件 p14 六类一一对应：性能、时效、可用、安全、审计、可维护；见第 5 章 |
| `M1`–`M5` | 课件 p44 必做功能 | 数据入库与质控、预报流水线、结果管理、方案管理、留痕；见第 7 章 |
| `O1`–`O4` | 课件选做功能 | 实时校正、预警推送（超警自动判别 + 消息通知）、集合预报、Web 界面（基础工作台）；见第 7 章 |

## 2. 用例视图（课程 UC1–UC5）

### 2.1 UC1 制作洪水预报（预报员）

- **课件原义：** 选择方案 → 载入状态与雨情 → 计算 → 查看过程线；3 min 内出结果。对应课件 p11 UC1、`M2`、`O4`。
- **角色：** `forecaster`（其他角色可只读查看结果，不可发起起报）。
- **主场景：** 登录工作台 → 选择当前活动方案 → 选择场次（`event_id`）或合法输入窗并核对冻结初态 → 提交起报（`POST /api/v1/forecasts`）→ 服务持久化快照与 `queued` 任务并立即返回 `202` → 后台 worker 调用独立模型服务 → 前端轮询至 `succeeded`/`failed` → 查看降雨倒挂柱、实测与模拟过程线、`DC`/`RMSE`/峰现时间/径流深误差与末状态 → 可按需导出逐时段 CSV。
- **前置条件：** 存在至少一个 `active` 方案；所需场次资料已入库；会话有效且角色为 `forecaster`。
- **后置条件：** 新增不可变输入快照、预报任务与结果记录（或脱敏失败记录）及对应审计；不修改既有预报、产品与快照。
- **可测验收口径：**
  - 起报受理返回 `202` 与 `forecast_id`；同幂等键同载荷重复提交至多创建一个任务，同键异载荷返回冲突。
  - 任务状态沿 `queued → running → succeeded | failed` 合法迁移，非法迁移被拒绝。
  - 成功预报保存全部逐时段过程线、指标、蓄水深与末状态；相同输入、参数与模型版本重算结果一致；无实测数据的未来时段误差指标为 `NA` 而非 0。
  - 逐时段 CSV 导出值与详情接口一致；回放/起报不覆盖原预报或产品。
  - 非 `forecaster` 调用起报接口返回 `403`。
- **覆盖需求：** FR-06、FR-07、FR-08、FR-10、FR-11；NFR-01、NFR-02。
- **裁剪：** 课件“3 min 内出结果”在本项目无硬性计时验收；设计目标为 40 时段单场端到端 p95 ≤ 10 s（开发机回环环境，尚无参考环境验收，见 NFR-01）。模型计算对象为虚拟合成资料。

### 2.2 UC2 签发预报产品（值班长）

- **课件原义：** 复核 → 签发 → 生成产品 → 推送并留痕；未签发不可发布。对应课件 p11 UC2、`M5`；`O2` 超警自动判别与消息通知已实现。
- **角色：** `chief`（其他角色可只读查询产品，不可退回、签发或更正）。
- **主场景：** 值班长复核成功预报 → 可退回草稿（填意见）→ 首次签发（`POST /api/v1/forecasts/{forecast_id}/issue`，仅 `opinion`）→ 系统冻结签发人、时间、意见、预报与版本引用并计算 `content_sha256`，写 `PRODUCT_ISSUED` 审计并生成产品事件通知 → 需要更正时，基于另一份新的成功草稿签发并显式提供 `supersedes_product_id`（被更正链尾产品），写 `PRODUCT_CORRECTION_ISSUED`，形成线性更正链。
- **前置条件：** 预报 `succeeded`；操作者角色为 `chief`；更正时目标产品已签发、同流域、来自不同预报且为当前链尾。
- **后置条件：** 新增不可变 `products` 记录与发布状态 `issued`；审计追加；通知入箱（本地 JSONL，可选 webhook）；原预报、原产品与既有审计不被修改。
- **可测验收口径：**
  - 非 `chief` 调用退回/签发返回 `403`；未成功预报签发返回 `409`；未签发草稿不能查询产品。
  - 退回记录意见并终止该草稿签发资格，不产生产品；退回、签发、更正均留痕。
  - 首次签发幂等重放返回首次产品；同键重放不产生第二份产品或审计；同一目标并发更正至多一个成功。
  - 非法更正引用（不存在、非已签发、跨流域、同一预报、已被替代）不产生产品、状态变化或审计。
  - 更正链可追溯至原产品；系统不提供产品撤回/作废接口。
- **覆盖需求：** FR-22、FR-23、FR-24、FR-05；NFR-05。
- **裁剪：** 课件“推送”在本项目实现为业务事件驱动的本地通知箱 + JSONL + 可选外部 webhook，不是生产短信或政务网关；未配置 webhook 时不声称外部送达；超警预警基于预报模拟流量与可配置阈值（O2），不与外部应急联动系统对接。

### 2.3 UC3 历史场次复盘（预报员）

- **课件原义：** 选择历史场次 → 重算/对比 → 导出误差分析；结果可复现。对应课件 p11 UC3、`M3`、`O4`。
- **角色：** 回放（重算）仅 `forecaster`；对比、逐时段 CSV 导出、误差分析 CSV 导出对 `forecaster`/`chief`/`admin`/`inspector` 四角色只读开放。
- **主场景：** 在工作台预报详情选择历史场次预报 → 以“快照回放”基于冻结快照与版本重算（`POST /api/v1/forecasts/{forecast_id}/replay`）→ 在对比区选择另一条已成功预报并生成对比（`GET /api/v1/forecasts/{forecast_id}/compare?other_forecast_id=...`）→ 查看两侧摘要、逐时段模拟过程线与指标差值 Δ → 点击“导出 CSV”导出逐时段 CSV（`getForecastExport`）或点击“导出误差分析 CSV”导出误差分析（`getForecastErrorAnalysis`）→ 核对重算复现性与导出值。
- **前置条件：** 存在可复盘的历史场次或已成功预报；回放需 `forecaster` 会话；对比需两条执行成功、时段网格相同且实测基线（冻结快照观测）相同的预报。
- **后置条件：** 回放创建新快照与新预报任务，不覆盖原预报、原产品或既有审计；对比与两类导出均为只读查询，不写库、不创建任务、不产生产品。
- **可测验收口径：**
  - 相同快照、参数与模型版本重算结果一致；四场冻结回归 4/4 冻结基线结果且 `DC_current ≥ DC_reference − 0.01` 门禁成立。
  - 对比返回 `base`、`other`、`points`、`deltas` 四段；逐时段差值与指标差值统一为 `other − base`，保留 6 位小数；任一角色调用返回一致结果（自动化用例覆盖四角色）。
  - 与自身对比返回 `409 STATE_CONFLICT`（`reason=same_forecast`）；时段序列不一致返回 `409`（`timeline_mismatch`）；观测基线不一致返回 `409`（`observed_baseline_mismatch`）；任一预报未成功返回 `409`（`forecast_not_succeeded`）。
  - 误差分析 CSV 含逐时段误差表（`period_index`、`timestamp`、`observed_q_m3s`、`sim_q_m3s`、`error_q_m3s`、`abs_error_q_m3s`、`relative_error_pct`）与 `metric,value` 汇总段（含 `na_reason`）；实测或模拟缺测时误差三列留空，不用模拟值填充；导出与详情指标完全一致。
  - 对比与导出不改变审计条数、预报条数与任何表内容；前端“导出 CSV”“导出误差分析 CSV”按钮与对比区可用（无头 Edge `checks=23 screenshots=1`）。
- **覆盖需求：** FR-09、FR-10、FR-11、FR-13、FR-14；NFR-01。
- **裁剪：** 复盘以“基于冻结快照回放 + 两条成功预报只读对比 + 误差分析导出”实现，不提供任意参数率定、实时校正或交互式调参重算。

### 2.4 UC4 管理模型与参数（管理员）

- **课件原义：** 注册版本 → 绑定参数集 → 灰度切换；随时可回滚。对应课件 p11 UC4、`M4`、`O4`。
- **角色：** `admin`（参数集查询、方案管理写接口仅管理员）；其他已登录角色可只读查询方案与调度定义。
- **主场景：** 管理员查看已登记的模型版本与参数集（模型版本启动时由 `_register_model_version` 只读登记；参数集由启动引导 `_register_param_sets` 或运行期 `POST /api/v1/param-sets` 登记）→ 需要新参数集版本时提交完整 `yaml_text` 与 `reason`（须 `Idempotency-Key`），系统校验 16 参数、名称/版本格式与 SHA-256 后追加为不可变新版本 → 创建方案（`POST /api/v1/schemes`，绑定流域、模型版本、参数集名称/版本与 `manual`/`daily`/`flood_season` 调度模式及可选调度定义，初始为 `draft`）→ 激活（`POST /api/v1/schemes/{scheme_id}/activate`）→ 需要灰度时对活动方案的已登记目标参数集版本发起 `POST /api/v1/schemes/{scheme_id}/rollouts`（`canary_percent` 1–99）→ 新建预报按 `SHA-256(rollout_id:forecast_id)` 的稳定分桶进入 `canary`（使用目标版本）或 `control`（使用方案当前绑定版本），分配结果与命中的版本引用随预报冻结并可通过预报详情 `rollout` 字段查看 → 可调整灰度比例（`POST /api/v1/rollouts/{rollout_id}/canary`）、晋升（`POST /api/v1/rollouts/{rollout_id}/promote`，将方案绑定更新为目标参数集版本并生成新方案修订）或回滚（`POST /api/v1/rollouts/{rollout_id}/rollback`，若方案已绑定目标则恢复基线绑定并生成新修订；若仍处 canary 则仅终止灰度不改方案绑定）→ 需要时停用或回滚方案（`deactivate` / `rollback`）→ 查看调度定义与游标（`getSchemeSchedule`）；废弃且未使用的方案可按 E-03 受控删除。
- **前置条件：** 模型版本已启动登记（只读清单）；参数集版本已启动登记或运行期登记（完整只读 YAML 参数集，含 16 个参数 `K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X`），目标模型版本已登记且与方案当前模型版本一致；管理员会话；灰度仅允许对 `active` 方案发起。
- **后置条件：** 参数集新版本写入不可变 `param_sets` 与 `param_set_artifacts` 并写 `PARAM_SET_REGISTERED` 审计；方案创建或状态迁移产生不可变 `scheme_revisions` 修订、追加审计；灰度写入 `version_rollouts`，每次新预报写入不可改删的 `forecast_rollout_assignments` 并保留冻结版本；`param_sets`/`param_set_artifacts`/`model_versions` 已登记内容只读不变；每流域至多一个活动方案；同一方案同一时刻至多一个 `canary` 灰度。
- **可测验收口径：**
  - 非 `admin` 调用参数集查询与方案管理写接口返回 `403`。
  - 仅 `admin` 可登记参数集与发起/调整/晋升/回滚灰度；同键同载荷重放返回首次结果，同键异载荷返回 `409 IDEMPOTENCY_KEY_REUSED`；重复登记已存在 `(name, version)` 返回 `409 VERSION_CONFLICT`；模型服务仍只接收冻结版本引用（含已登记 YAML 文本与 SHA-256），对哈希/名称/版本不匹配、缺字段或非法参数返回 `422`。
  - 修改冻结参数文件或指纹校验不符的登记被拒绝；已登记参数集/artifacts 不可更新/删除（触发器保护）；`param_sets` 无状态字段；运行期登记同名的更高版本为独立新记录，不覆盖旧版本。
  - 登记校验：`yaml_text` 须为完整参数集 YAML（`schema_version/name/version/parameters/provenance`），名称符合 `^[A-Za-z0-9_-]{1,64}$`，版本为 SemVer（如 `1.0.0`），16 个参数齐全且数值合法；`canary_percent` 为 1–99 整数，原因去除空白后 2–500 字符；错误返回 `422 VALIDATION_ERROR`。
  - 灰度：`draft`/`inactive` 方案、未登记目标或目标模型版本不一致返回 `409`/`422`；同一方案并发发起第二个灰度返回 `409 STATE_CONFLICT`；分桶 `bucket = SHA-256(rollout_id + ':' + forecast_id)` 前 4 字节 mod 100，`bucket < canary_percent` 命中 `canary`，否则 `control`；同一预报重放/回放沿用冻结版本；调整比例只影响比例值，不追溯改变既有预报；晋升/回滚幂等重放返回首次响应，终态再次操作返回 `409 STATE_CONFLICT`，非 `canary` 状态不可再调整比例。
  - 回滚与审计：晋升把方案绑定改为目标参数集并生成 `ROLLOUT_PROMOTED` 修订；绑定目标后回滚恢复灰度启动时的 `base` 绑定并生成 `ROLLOUT_ROLLED_BACK` 修订；仍处 canary 时回滚返回 `binding_changed=false`；方案停用自动终止进行中的灰度（`end_reason` 含 `SCHEME_DEACTIVATED`，审计 `automatic=true`）；已有灰度历史的方案不可受控删除；所有灰度写操作追加 `ROLLOUT_STARTED`/`ROLLOUT_PERCENT_CHANGED`/`ROLLOUT_PROMOTED`/`ROLLOUT_ROLLED_BACK` 审计并保持哈希链可校验；旧预报的版本引用与灰度分配不因晋升/回滚而改变。
  - 同一流域并发激活至多一个成功；旧版本只读保留；激活、停用、回滚在同一事务记录操作者、时间、前后状态、原因与审计。
  - 调度参数按模式校验（见 E-01）；删除仅按 E-03 条件执行；灰度行为见上述验收口径（`tests/test_r4_rollout.py` 4 项自动化覆盖）。
- **覆盖需求：** FR-15、FR-16、FR-17、FR-18、FR-19、FR-21；NFR-06。
- **裁剪：** 课件“注册版本、绑定参数集、灰度切换”在本项目裁剪为：模型版本（模型代码/结构）仅在应用启动时只读登记，运行期不提供注册模型代码/结构或修改已登记参数值的接口；参数集可在运行期由管理员提交完整只读 YAML 追加登记为新版本（只追加、哈希冻结、留痕，不覆盖旧版本），并通过方案绑定与任务级百分比分桶实现参数集版本的灰度、晋升与回滚；不提供分布式流量路由、模型版本/模型结构灰度、按实例蓝绿或任意参数热更新。

### 2.5 UC5 数据质量巡检（系统自动）

- **课件原义：** 定时质控 → 缺测/异常 → 告警值班群；异常 5 min 内告警。对应课件 p11 UC5、`M1`、`M5`；超警判别与消息通知由 O2 提供。
- **角色：** 系统自动（启动引导 `bootstrap_application` 与后台 `OperationsWorker`）；`inspector` 确认告警；`admin`/`inspector` 查看告警与每日监控。
- **主场景：** 应用启动时登记只读参数/模型版本、幂等导入四场黄金资料与质控样本（`import_all_golden` / `import_qc_samples`）；运行期 `OperationsWorker` 默认启用并按 `QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS`（默认 5.0 s）轮询收件箱目录，将 `<event_id>*.csv` 吸收为独立批次（`import_golden_event`）→ 按表头/编码/行数/时间/摘要校验并按规则（`missing_value`、`negative_value`、`range_violation`、`time_regression`、`interval_violation`、`schema_violation`）生成告警 → 业务事件写入 `notifications` 并投递本地 JSONL 与可选 webhook（`ensure_alert_notifications` / `dispatch_notifications`）→ `inspector` 通过 `GET /api/v1/qc/alerts` 查询、`POST /api/v1/qc/alerts/{alert_id}/acknowledge` 确认并留痕 → 每日运行监控可见。
- **前置条件：** 事件已登记；收件箱目录存在（默认应用库同级 `inbox/`）；`QINGHE_OPERATIONS_WORKER_ENABLED` 未关闭。
- **后置条件：** 批次、观测（不可变）、告警、通知记录与审计持久化；原始观测与文件不被改写；缺测不补零冒充观测。
- **可测验收口径：**
  - 黄金资料四场各 40 时段可查询与回放；质控样本覆盖各规则并生成对应告警；问题数据进入告警而非被静默接受。
  - 重复投放同内容文件由 `(source_name, raw_sha256)` 幂等，只追加新批次、不改历史批次；无已知事件前缀的文件被忽略并记录日志。
  - 仅 `inspector` 可确认待确认告警并填写备注，记录操作者、时间、前后状态并追加审计；`admin` 仅可查询告警与监控。
  - 通知按间隔（`QINGHE_NOTIFICATION_RETRY_SECONDS`，默认 30 s）受约束重试，投递失败可见于健康与通知状态且不影响已提交业务；同事件通知幂等。
  - 每日运行监控仅 `inspector`/`admin` 可查询；`/health` 在依赖异常时如实报告。
- **覆盖需求：** FR-01、FR-02、FR-03、FR-04、FR-05、FR-27；NFR-02、NFR-03。
- **裁剪：** 课件“定时质控、异常 5 min 内告警”在本项目裁剪为“收件箱轮询（默认 5 s 轮询周期）+ 导入时质控 + 事件通知投递”；未接入真实遥测或以整点为节拍的定时采集，未做 5 min/10 min 时效的长稳计时验收；通知通道为本地 JSONL、可选 webhook 与企业微信群机器人，不等同于生产短信网关；超警自动判别见 FR-05 与 O2。

## 3. 功能需求清单（FR）

> 实现位置为仓库中的真实文件/函数/表；“测试/证据”列出主要自动化用例与验证证据。`report/build/uc4-pytest.log`、`uc4-contract.log`、`uc4-coverage.log`、`uc4-ruff.log` 为最终验证日志；`_evidence/forecast-review/` 与 `_evidence/r6-browser-controls/` 保存无头 Edge 与界面证据。

### 3.1 资料接入与质量巡检（UC5 / M1）

| 编号 | 功能需求与验收要点 | 课件对应 | 实现位置 | 测试/证据 |
|---|---|---|---|---|
| FR-01 | **业务资料只读查询。** 已登录角色可查询洪水场次列表与站点观测序列（按场次/站点/时段），供起报、复盘与工作台展示；观测与批次只读。 | UC5、UC3（前置）、O4 | `src/qinghe/api.py` `list_events` / `get_station_series`；`src/qinghe/storage.py` `events`、`stations`、`observations`、`data_batches`；`web/index.html` 工作台 | `tests/test_backend.py` `BackendContractTests`；`tests/test_day29.py`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-e2e.json` |
| FR-02 | **资料批次导入与不可变性。** 启动引导幂等导入黄金四场与质控样本；运行期 `OperationsWorker` 轮询收件箱吸收来报为独立批次，校验 CSV 表头/编码/行数/时间与内容摘要；同一 `(source_name, raw_sha256)` 幂等，重复投放不重复入库；`data_batches`、`observations` 不可改删。 | UC5、M1 | `src/qinghe/storage.py` `bootstrap_application` 调用链、`initialize_app_database`、`import_all_golden`、`import_qc_samples`、`import_golden_event`；`src/qinghe/operations_worker.py` `OperationsWorker._scan_inbox`；`src/qinghe/security.py` `bootstrap_application` | `tests/test_day28.py` `InboxAndNotificationTests`；`tests/test_backend.py`；`report/build/uc4-pytest.log`；`_evidence/business-control-and-issuance/README.md` |
| FR-03 | **质控规则与告警生成。** 导入时按规则检出缺测、负值、范围异常、时间回退、间隔异常与表结构问题，生成带批次、场次、时段、站点、列、规则、严重级与说明的 `qc_alerts`；原始观测不改写，缺测不补零。 | UC5、M1 | `src/qinghe/storage.py` `evaluate_golden_csv`、`import_golden_event`；`qc_alerts` 表（`rule_code` CHECK 六类规则）；`configs/qc_rules.yaml`（规则配置） | `tests/test_day28.py` `AlertAndMonitoringTests`；`tests/test_backend.py`；`report/build/uc4-pytest.log` |
| FR-04 | **告警查询与确认。** `inspector`/`admin` 可按状态、场次检索告警；仅 `inspector` 可确认待确认告警并填写备注，记录操作者、时间、前后状态并追加 `QC_ALERT_ACKNOWLEDGED` 审计；非 `inspector` 确认返回 `403`。 | UC5、M1、M5 | `src/qinghe/api.py` `list_qc_alerts` / `acknowledge_qc_alert`；`src/qinghe/qc.py` `acknowledge_alert`、`alert_view`；`src/qinghe/governance.py` `append_audit` | `tests/test_day28.py` `AlertAndMonitoringTests`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-alerts-acknowledged.png` |
| FR-05 | **业务事件通知与超警预警。** 产品签发/更正（`product_issued`）、预报失败（`forecast_failed`）、质控告警（`qc_alert`）与超警预警（`flood_warning`）由业务事件写入 `notifications` 通知箱并投递本地 JSONL；可配置 webhook、企业微信机器人地址、超时与重试间隔；投递失败记入通知状态并显示在健康检查中，不影响已提交业务事务；同事件通知幂等。预报成功落库时，系统在同一事务内将模拟流量过程与 `configs/warning/thresholds.yaml` 中按升序配置的警戒/保证流量阈值比较，达到最高超阈值级别即写入不可删除的 `flood_warnings`（含来源预报、场次、阈值、峰值、首次超阈值时间、超阈值时段数与说明）并写入通知箱；所有已认证角色可查询，仅 `inspector` 可确认并写 `FLOOD_WARNING_ACKNOWLEDGED` 审计；阈值可通过配置文件或 `QINGHE_WARNING_THRESHOLDS_PATH` 覆盖，无需改代码。 | UC5、UC2、O2 | `src/qinghe/warnings.py` `load_warning_config`、`evaluate_forecast_warnings`、`list_warnings`、`acknowledge_warning`、`ensure_warning_notifications`；`src/qinghe/notifications.py` `enqueue_flood_warning_notification`、`format_wecom_message`、`dispatch_notifications`；`src/qinghe/forecasting.py` `mark_forecast_succeeded`；`src/qinghe/api.py` `warnings_list` / `warning_acknowledge`；`configs/warning/thresholds.yaml`；`flood_warnings`、`notifications` 表 | `tests/test_day28.py` `InboxAndNotificationTests`；`tests/test_day27.py` `ForecastFailureTests`；`tests/test_o2_warning.py` 6 项（阈值配置校验、超警判别与通知、未超阈值不告警、最高级别/自定义阈值、查询确认 RBAC/幂等/审计、企微文案）；`report/build/uc4-pytest.log` |

### 3.2 起报与回放（UC1 / UC3 / M2 / M3）

| 编号 | 功能需求与验收要点 | 课件对应 | 实现位置 | 测试/证据 |
|---|---|---|---|---|
| FR-06 | **手工起报。** 仅 `forecaster` 可对活动方案提交起报：选择 `event_id` 或合法输入窗与初态；服务校验角色、方案状态、输入完整性、参数版本与幂等键，持久化不可变输入快照与 `queued` 任务后立即返回 `202`；同键同载荷至多一个任务，同键异载荷冲突。 | UC1、M2 | `src/qinghe/api.py` `create_forecast`；`src/qinghe/forecasting.py` `create_forecast`、`_build_snapshot`、`_resolve_event_snapshot`、`_resolve_window_snapshot`、`_verify_frozen_registry`；`input_snapshots`、`forecasts`、`idempotency_keys` 表 | `tests/test_day27.py` `ForecastSuccessTests`（如 `test_historical_forecast_result_csv_query_idempotency_and_replay`、`test_only_active_scheme_can_forecast_and_snapshot_is_frozen`）；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-forecast-detail.png` |
| FR-07 | **异步模型计算与结果冻结。** 后台 `ForecastWorker` 认领 `queued` 任务，经受控 HTTP 调用独立模型服务（`POST /api/v1/models/xaj/run`、`GET /api/v1/models/xaj/jobs/{job_id}`），状态沿 `queued → running → succeeded | failed` 合法迁移；成功时保存逐时段过程线、指标（`DC`/`RMSE`/峰现时间/径流深误差等）、蓄水深与末状态；无实测时段指标为 `NA`。 | UC1、M2 | `src/qinghe/forecast_worker.py`；`src/qinghe/model_service.py`；`src/qinghe/forecasting.py` `claim_next_forecast`、`mark_forecast_succeeded`、`mark_forecast_failed`；`forecasts`、`forecast_points`、`forecast_metrics` 表；模型服务 `model_jobs` 库 | `tests/test_day27.py` `ForecastSuccessTests`；`tests/test_engine.py`、`tests/test_water_balance.py`、`tests/test_golden.py`；`report/build/uc4-pytest.log` |
| FR-08 | **失败重试与终态。** 仅对模型调用超时、连接失败与显式可重试的临时服务异常执行有界指数退避（默认总尝试 3 次 = 首次 + 2 次重试，基础间隔 0.25 s）；参数、契约、输入、令牌或结果结构错误不重试；每次尝试前持久推进 `attempt_count`；耗尽或不可重试后进入终态 `failed`，保存脱敏错误，不产生产品、不自动复活；人工恢复通过新预报或回放完成；失败写通知与审计。 | UC1、M2 | `src/qinghe/forecast_worker.py`；`src/qinghe/settings.py`（`QINGHE_FORECAST_MAX_RETRIES=2`、`QINGHE_FORECAST_RETRY_BACKOFF_SECONDS=0.25`）；`src/qinghe/forecasting.py` `record_forecast_attempt`、`mark_forecast_failed`、`recover_interrupted_forecasts`；`notifications.enqueue_forecast_failed_notification` | `tests/test_day27.py` `ForecastFailureTests`；`tests/test_day29.py` `RetryForecastTests`；`report/build/uc4-pytest.log` |
| FR-09 | **历史场次回放。** 仅 `forecaster` 可对已有预报/快照发起回放（`POST /api/v1/forecasts/{forecast_id}/replay`）；基于既有冻结快照与版本创建新预报任务并留存结果，不覆盖原预报、产品或既有审计。 | UC3、M3 | `src/qinghe/api.py` `replay_forecast`；`src/qinghe/forecasting.py` `replay_forecast`；`forecasts`、`input_snapshots` 表 | `tests/test_day27.py` `ForecastSuccessTests`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-replay-draft.png` |
| FR-10 | **预报结果查询。** 已登录角色可分页查询预报列表与单条详情（过程线、实测叠加、指标、末状态、发布/产品状态、版本与快照引用、初态校正记录）；工作台展示降雨倒挂柱、实测与模拟过程线。 | UC1、UC3、M3、O4 | `src/qinghe/api.py` `list_forecasts` / `get_forecast`；`src/qinghe/forecasting.py` `list_forecasts`、`get_forecast_detail`、`_point_view`、`_metrics_view`；`web/index.html` | `tests/test_day27.py`、`tests/test_phase2.py`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-e2e.json`（checks=42 screenshots=9） |
| FR-11 | **逐时段 CSV 导出。** 已登录角色可导出成功预报的逐时段 CSV（`getForecastExport`），内容与详情过程线一致，带来源标识与标准转义；未成功预报导出返回 `409`；只读不写库。 | UC3、UC1、M3 | `src/qinghe/api.py` `get_forecast_export`；`src/qinghe/forecasting.py` `export_forecast_csv`、`_require_succeeded_result`；`web/index.html` “导出 CSV”按钮 | `tests/test_day27.py`；`tests/test_uc3_review.py`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-e2e.json` |
| FR-12 | **排队期初态校正（扩展 E-01）。** 仅 `chief` 可对 `queued` 且未被认领的预报提交校正：须幂等键、至少 2 字符原因与严格七键 `state0`（`WU/WL/WD/S/QS/QI/QG`，有限非负）；系统创建并冻结新快照，任务改引新快照，旧快照保留；写校正版本、前值、后值、操作者、原因、`request_id` 与 `FORECAST_INITIAL_STATE_ADJUSTED` 审计；`running`/终态任务拒绝；同键同载荷重放、同键异载荷冲突。 | E-01（项目扩展；课件 O1 实时校正未实现） | `src/qinghe/api.py` `adjust_forecast_initial_state`；`src/qinghe/adjustments.py`（校正域逻辑）；`src/qinghe/forecasting.py`；`initial_state_adjustments` 表；`web/index.html` 值班长校正入口 | `tests/test_phase2.py` `AdjustmentTests`（`test_chief_adjustment_versioned_idempotent_immutable_and_queued_only`、`test_adjustment_permissions_and_input_validation_do_not_mutate`）；`report/build/uc4-pytest.log` |

### 3.3 对比与误差分析（UC3 / M3）

| 编号 | 功能需求与验收要点 | 课件对应 | 实现位置 | 测试/证据 |
|---|---|---|---|---|
| FR-13 | **两条成功预报只读对比。** `compareForecasts`（`GET /api/v1/forecasts/{forecast_id}/compare?other_forecast_id=...`）返回 `base`、`other`（`ForecastComparisonSide`）、`points`（`ForecastComparisonPoint` 逐时段模拟、观测、模拟差 Δ）与 `deltas`（`MetricDeltas`，指标差 `other − base`，保留 6 位小数）；四角色均可调用且结果一致；只读不写库、不创建任务。与自身比较返回 `409 STATE_CONFLICT`（`reason=same_forecast`）；时段序列不一致 `409`（`timeline_mismatch`）；观测基线不一致 `409`（`observed_baseline_mismatch`）；任一预报未成功 `409 STATE_CONFLICT`（`forecast_not_succeeded`）；不存在的预报 `404 RESOURCE_NOT_FOUND`。 | UC3、M3 | `src/qinghe/api.py` `compare_forecasts`；`src/qinghe/forecasting.py` `compare_forecasts`、`_comparison_side`、`_delta`、`_require_succeeded_result`；`openapi.yaml` `compareForecasts` 与 `ForecastComparison`/`ForecastComparisonSide`/`ForecastComparisonPoint`/`MetricDeltas`；`web/index.html` 对比区（“生成对比”） | `tests/test_uc3_review.py` 前 3 项：`test_compare_identical_replays_is_read_only_and_available_to_all_roles`、`test_compare_different_active_schemes_reports_signed_deltas`、`test_compare_rejects_timeline_and_observed_baseline_mismatch`；`scripts/ui_smoke_uc3_review.mjs`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/ui-e2e.json`（checks=23 screenshots=1）、`ui-forecast-compare.png` |
| FR-14 | **误差分析 CSV 导出。** `getForecastErrorAnalysis`（`GET /api/v1/forecasts/{forecast_id}/error-analysis`）对成功预报导出误差分析 CSV：第一段逐时段误差表（`period_index`、`timestamp`、`observed_q_m3s`、`sim_q_m3s`、`error_q_m3s`、`abs_error_q_m3s`、`relative_error_pct`，误差 = 模拟 − 实测，保留 6 位小数，实测缺测时留空不填充），空行后第二段 `metric,value` 汇总（含 `na_reason`，与详情指标一致）；UTF-8 BOM、CRLF、RFC 4180；四角色可调用；只读不写库；未成功预报 `409`、不存在 `404`。 | UC3、M3 | `src/qinghe/api.py` `get_forecast_error_analysis`；`src/qinghe/forecasting.py` `export_forecast_error_analysis_csv`、`_require_succeeded_result`；`openapi.yaml` `getForecastErrorAnalysis`；`web/index.html` “导出误差分析 CSV”按钮 | `tests/test_uc3_review.py` 后 2 项：`test_error_analysis_csv_is_complete_read_only_and_role_accessible`、`test_review_endpoints_require_succeeded_results_and_reject_bad_queries`；`scripts/ui_smoke_uc3_review.mjs`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/ui-e2e.json`（checks=23 screenshots=1） |

### 3.4 方案、模型与参数版本（UC4 / M4）

| 编号 | 功能需求与验收要点 | 课件对应 | 实现位置 | 测试/证据 |
|---|---|---|---|---|
| FR-15 | **模型与参数版本登记、灰度与回滚。** 模型版本启动时由 `_register_model_version` 只读登记（运行期不注册模型代码/结构）；参数集版本启动时由 `_register_param_sets` 登记只读 YAML（16 个参数 `K/WUM/WLM/WDM/C/B/IM/SM/EX/KI/KG/CS/CI/CG/KE/X`），也可由 `admin` 运行期经 `POST /api/v1/param-sets` 提交完整 YAML 与原因追加登记，校验 16 参数、名称/SemVer、YAML 结构、数值与 SHA-256 并写 `param_set_artifacts`；`param_sets`/`param_set_artifacts` 无状态字段，已登记版本不可更新/删除（触发器保护），重复 `(name, version)` 返回 `409 VERSION_CONFLICT`；`admin` 可查询参数集列表与单条（`listParamSets` / `getParamSet`，其余角色 `403`）。`admin` 可对活动方案启动参数集版本灰度（`startRollout`，目标已登记且模型版本一致，比例 1–99）、调整比例（`changeRolloutCanary`）、晋升（`promoteRollout`，更新方案绑定并生成修订）或回滚（`rollbackRollout`，绑定目标时恢复基线并生成修订，仍处 canary 则仅终止）；同一方案同时至多一个 `canary`；新建预报按 `SHA-256(rollout_id:forecast_id)` 稳定分桶进入 `canary`/`control`，分配与命中版本随预报冻结写入不可改删的 `forecast_rollout_assignments`，旧预报不因晋升/回滚改变；已登录角色可读灰度列表/详情；方案停用及方案被其他方案的新激活或回滚取代时自动终止灰度并留痕，已有灰度历史的方案不可删除；模型服务按请求携带的已登记 YAML 与 SHA-256 校验并计算运行期版本，哈希/名称/版本不符或字段不完整返回 `422`（内置版本不带 YAML/SHA 时仍按只读磁盘参数集校验）。 | UC4、M4（运行期仅参数集版本登记与灰度/回滚；模型代码/结构仅启动登记） | `src/qinghe/security.py` `bootstrap_application`、`_register_param_sets`、`_register_model_version`；`src/qinghe/registry.py` `verify_registered_param_set`、`verify_all_registered_param_sets`；`src/qinghe/rollout.py` `register_param_set`、`start_rollout`、`change_canary_percent`、`promote_rollout`、`rollback_rollout`、`resolve_forecast_versions`、`rollout_view`；`src/qinghe/api.py` `list_param_sets`/`get_param_set`/`register_param_set`、`start_rollout`/`change_rollout_canary`/`promote_rollout`/`rollback_rollout`/`list_scheme_rollouts`/`list_rollouts`/`get_rollout`；`src/qinghe/governance.py` `_abort_open_rollouts`；`src/qinghe/storage.py` `param_sets`、`param_set_artifacts`、`model_versions`、`version_rollouts`、`forecast_rollout_assignments` 表与 `param_sets_no_*`/`param_set_artifacts_no_*`/`forecast_rollout_assignments_no_*` 触发器；`src/qinghe/forecasting.py`、`src/qinghe/forecast_worker.py`、`src/qinghe/model_service.py` 的版本解析与校验；`src/xaj/model.py` `PARAM_NAMES`；`src/qinghe/config.py` `load_param_set_text`；`openapi.yaml` 操作与 `ParamSetRegisterRequest`/`ParamSetRegistration`/`Rollout*` 模型 | `tests/test_r4_rollout.py` `RolloutApiTests` 4 项（参数集登记幂等/只读/审计，灰度分桶/晋升/回滚与旧预报冻结，canary 回滚与方案停用自动终止，模型服务校验并使用运行期 YAML）；`tests/test_backend.py` `FrozenValidatorParityTests`、`BackendContractTests`；`tests/test_validator.py`；`tests/test_golden.py`；`109 passed, 60 subtests passed` |
| FR-16 | **方案创建与修订。** 仅 `admin` 可创建方案（`POST /api/v1/schemes`）：绑定名称、流域、模型名称/版本、参数集名称/版本与调度模式（`manual`/`daily`/`flood_season`）及可选调度定义，初始状态 `draft`；创建与每次状态变化生成不可变 `scheme_revisions` 修订，原修订不原地覆盖。 | UC4、M4 | `src/qinghe/api.py` `create_scheme`；`src/qinghe/governance.py` `create_scheme`、`_record_scheme_revision`；`schemes`、`scheme_revisions` 表（`scheme_revisions_no_update`/`scheme_revisions_no_delete` 触发器） | `tests/test_day27.py` `SchemeGovernanceTests`；`tests/test_backend.py`；`report/build/uc4-pytest.log` |
| FR-17 | **方案查询。** 已登录角色可查询方案列表与单条详情（含当前状态、修订号、调度定义与调度模式）；普通读取隐藏已受控删除方案；参数集引用与版本可见。 | UC4、O4 | `src/qinghe/api.py` `list_schemes` / `get_scheme`；`src/qinghe/governance.py` `list_schemes`、`scheme_view`；`web/index.html` 方案页 | `tests/test_day27.py`、`tests/test_scheme_delete.py`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-schemes.png` |
| FR-18 | **方案激活、停用与回滚。** 仅 `admin` 可激活、停用或回滚方案；每流域至多一个活动方案；激活、停用、回滚在同一事务记录操作者、时间、前后状态、原因与审计，并生成新修订；回滚恢复目标历史修订定义（以新修订记录，不删除历史）；并发生效冲突被拒绝且不留不完整数据。 | UC4、M4 | `src/qinghe/api.py` `activate_scheme` / `deactivate_scheme` / `rollback_scheme`；`src/qinghe/governance.py` `transition_scheme`；`schemes`、`scheme_revisions`、`audit_logs` 表 | `tests/test_day27.py` `SchemeGovernanceTests`；`tests/test_backend.py`；`report/build/uc4-pytest.log` |
| FR-19 | **方案调度定义与游标查询。** 方案可配置 `manual`、`daily`、`flood_season` 调度模式；`daily`/`flood_season` 须登记本地时间 `local_time`（`Asia/Shanghai`）、数据源 `source_event_id` 与 `lead_periods=1..n_periods`，汛期模式另要求同年 `flood_start < flood_end` 的 `MM-DD`；`manual` 必须省略调度定义；`activate` 后初始化调度游标；`GET /api/v1/schemes/{scheme_id}/schedule` 向已登录角色返回定义与游标；无任意重置游标的公共接口。 | E-01（项目扩展） | `src/qinghe/api.py` `create_scheme`、`get_scheme_schedule`；`src/qinghe/governance.py` `_validate_schedule`、`scheme_schedule_view`；`src/qinghe/scheduler.py`；`scheme_schedules` 表 | `tests/test_phase2.py` `ScheduleTests`；`report/build/uc4-pytest.log` |

### 3.5 产品复核、签发与更正（UC2 / M5）

| 编号 | 功能需求与验收要点 | 课件对应 | 实现位置 | 测试/证据 |
|---|---|---|---|---|
| FR-22 | **复核退回。** 仅 `chief` 可退回成功预报草稿（`POST /api/v1/forecasts/{forecast_id}/return`，请求体 `ReviewRequest(opinion)`）；记录意见并终止该草稿签发资格，发布状态转 `returned`，不产生产品，写审计；退回意见随记录留档。 | UC2、M5 | `src/qinghe/api.py` `return_forecast`；`src/qinghe/products.py`；`forecasts`、`audit_logs` 表 | `tests/test_day28.py` `ProductWorkflowTests`；`report/build/uc4-pytest.log` |
| FR-23 | **首次签发与产品查询。** 仅 `chief` 可对成功预报签发（`POST /api/v1/forecasts/{forecast_id}/issue`，首次仅提交 `opinion`）；签发冻结签发人、时间、意见、预报与版本引用并计算 `content_sha256`，写 `PRODUCT_ISSUED` 审计并生成产品事件通知；产品不可改、不可删；首次签发幂等重放返回首次产品；同键重放不产生第二份产品或审计。已登录角色可查询预报产品（`getForecastProduct`）与按产品 ID 查询（`getProduct`）；未签发草稿不能查询产品；未成功预报签发返回 `409`。 | UC2、M5 | `src/qinghe/api.py` `issue_product`、`get_forecast_product`、`get_product`；`src/qinghe/products.py`；`products` 表（`products_no_update`/`products_no_delete` 触发器）；`notifications.enqueue_product_notification`；`openapi.yaml` `IssueProductRequest`、`Product`、`ProductContent` | `tests/test_day28.py` `ProductWorkflowTests`；`tests/test_backend.py`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-product-issued.png` |
| FR-24 | **产品更正链。** 更正须基于另一份新的成功草稿签发，并在 `IssueProductRequest` 显式提供 `supersedes_product_id`；目标须存在、已签发、同流域、来自不同预报且为当前链尾；新 `content_json` 含引用并纳入 SHA-256，写 `PRODUCT_CORRECTION_ISSUED` 审计并生成更正产品事件通知；更正形成线性链（部分唯一索引保护），不修改原预报、原产品或既有审计；同键先重放；目标缺失/非法/已替代分别返回 `404 RESOURCE_NOT_FOUND` / `409 CORRECTION_TARGET_INVALID` / `409 PRODUCT_ALREADY_SUPERSEDED`；同一目标并发更正至多一个成功；不提供产品撤回/作废。 | UC2、M5 | `src/qinghe/api.py` `issue_product`；`src/qinghe/products.py`；`src/qinghe/governance.py` `append_audit`、`read_idempotent`、`save_idempotent`；`products.supersedes_product_id` 部分唯一索引；`notifications.enqueue_product_notification` | `tests/test_day28.py` `ProductWorkflowTests`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-product-corrected.png` |

### 3.6 认证、最小权限与运行支撑（E-02 / E-04）

| 编号 | 功能需求与验收要点 | 课件对应 | 实现位置 | 测试/证据 |
|---|---|---|---|---|
| FR-25 | **登录、会话与当前用户。** `POST /api/v1/auth/login` 校验用户名与口令（加盐慢哈希，PBKDF2 迭代次数可配），签发会话令牌；`GET /api/v1/auth/me` 返回当前用户，`POST /api/v1/auth/logout` 使会话失效；会话默认 30 min（`QINGHE_SESSION_TTL_MINUTES`），令牌不落日志；引导时按 `QINGHE_BOOTSTRAP_PASSWORD` 创建四个角色账号，口令长度至少 8 字符。 | E-04（项目扩展） | `src/qinghe/api.py` `login`、`current_user`、`logout`；`src/qinghe/security.py` `bootstrap_application`、`create_session`、`hash_password`、`verify_password`、`hash_session_token`；`users`、`sessions` 表 | `tests/test_backend.py` `BackendContractTests`；`tests/test_day27.py`；`report/build/uc4-pytest.log` |
| FR-26 | **四角色最小权限。** 业务接口按 `admin`/`forecaster`/`chief`/`inspector` 实施最小权限：起报/回放仅 `forecaster`；退回/签发/更正/初态校正仅 `chief`；参数集登记与查询、方案管理写、灰度启动/调整/晋升/回滚、方案删除、审计列表仅 `admin`；灰度列表/详情对已登录角色只读开放；告警确认仅 `inspector`、告警与日监控为 `inspector`/`admin`；越权返回 `403`、未认证返回 `401`；管理写接口的权限断言由契约校验工具核对。 | E-04（项目扩展） | `src/qinghe/api.py` `require_roles` 与各路由依赖；`src/qinghe/security.py`；`tools/validate_contract.py`（RBAC 断言，含 操作）；`openapi.yaml` `x-required-roles` | `tests/test_day27.py`、`tests/test_day28.py`、`tests/test_phase2.py`、`tests/test_uc3_review.py`、`tests/test_r4_rollout.py`；`python tools/validate_contract.py`：`operations=42 app_writes=17 schemas=84 refs=348` 且 RBAC/信任边界检查通过；全量 pytest `109 passed, 60 subtests passed` |

### 3.7 自动调度、监控、审计与删除（E-01 / E-02 / E-03）

| 编号 | 功能需求与验收要点 | 课件对应 | 实现位置 | 测试/证据 |
|---|---|---|---|---|
| FR-20 | **自动调度执行与游标推进。** `daily`/`flood_season` 方案激活后由应用内 `ScheduleWorker` 默认启用并轮询到期窗口（`QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS` 默认 5.0 s），到期以事务创建 `queued` 预报与 `schedule_runs` 槽位，不直接执行模型；后续窗口仅在前序成功后使用其末状态与后继输入创建；前序未完成则等待；前序终态失败进入 `blocked/PREDECESSOR_FAILED`，输入耗尽进入 `exhausted/INPUT_EXHAUSTED` 并留通知/审计；重启边界与游标持久化可验证。 | E-01（项目扩展） | `src/qinghe/scheduler.py` `next_due_after`、`_tick_one`、`run_schedule_tick`、`ScheduleWorker`、`_insert_skipped`；`src/qinghe/settings.py`；`scheme_schedules`、`schedule_runs` 表；`web/index.html` 调度状态展示 | `tests/test_phase2.py` `ScheduleTests`、`LegacyMigrationTests`；`report/build/uc4-pytest.log`；`_evidence/scheduled-forecast-increment/README.md` |
| FR-21 | **受控删除未使用方案（扩展 E-03）。** 仅 `admin` 可调用 `DELETE /api/v1/schemes/{scheme_id}`，须带 `Idempotency-Key` 与原因；活动方案须先停用；仅未使用的 `draft` 或已停用且无预报、无 `schedule_runs` 的 `inactive` 方案可删除；同事务写 `scheme_deletions` 墓碑与 `SCHEME_DELETED` 审计，不物理删除 `schemes`/`scheme_revisions`；普通读取隐藏，重复删除返回 `404`；同键同载荷重放首次结果，同键异载荷返回 `409 IDEMPOTENCY_KEY_REUSED`；墓碑与修订受触发器保护；删除不可撤销；工作台提供管理员删除入口。 | E-03（原 SRS UC8 改编号） | `src/qinghe/api.py` `delete_scheme`；`src/qinghe/governance.py` `delete_scheme`、`save_idempotent`；`scheme_deletions` 表与 `scheme_deletions_no_update`/`scheme_deletions_no_delete` 触发器；`web/index.html` 删除入口 | `tests/test_scheme_delete.py` `SchemeDeletionTests`；`report/build/uc4-pytest.log` |
| FR-27 | **健康检查与每日运行监控。** `GET /health` 公开区分应用、数据库、参数注册表、模型服务与通知通道，返回进程运行时间、资源与 HTTP 请求统计（最近 500 样本）；`GET /api/v1/monitoring/daily` 仅 `inspector`/`admin` 可查询，包含资料到达率、缺测数、预报总数与成功率、平均耗时、滚动 `DC`、告警与通知状态；依赖异常时如实报告（如 `degraded`），不伪造健康。 | E-02（原 SRS UC7 改编号） | `src/qinghe/api.py` `get_health`、`get_daily_monitoring`；`src/qinghe/observability.py`；`src/qinghe/qc.py` `get_daily_monitoring`；`src/qinghe/notifications.py` `configured_channels` | `tests/test_day29.py` `ObservabilityTests`；`tests/test_day28.py` `AlertAndMonitoringTests`；`tests/test_day27.py`（健康检查）；`report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-monitoring.png` |
| FR-28 | **审计日志与哈希链。** 关键业务写操作（起报、成功/失败、回放、退回、签发/更正、告警确认、初态校正、方案创建/迁移、受控删除、参数集登记、灰度启动/比例调整/晋升/回滚/自动终止等）追加 `audit_logs`，包含操作者/系统、时间、动作、实体、前后状态、请求标识与结果；`GET /api/v1/audit-logs` 仅 `admin` 可查询（分页）；审计记录不可改删（触发器保护），哈希链（`prev_hash`/`entry_hash`）可校验；访问日志与模型调用日志以 JSON Lines 落盘，可按 `request_id`/`forecast_id` 关联，不记录口令、令牌或认证头；日志无内建轮转，由运维配置。 | E-02、M5 | `src/qinghe/governance.py` `append_audit`、`audit_view`、`verify_audit_chain`、`list_audit_logs`；`src/qinghe/rollout.py` 的登记与灰度写路径；`src/qinghe/api.py` `list_audit_logs`；`src/qinghe/observability.py`；`audit_logs` 表与 `audit_logs_no_update`/`audit_logs_no_delete` 触发器 | `tests/test_day29.py` `ObservabilityTests`；`tests/test_day28.py` `AlertAndMonitoringTests`；`tests/test_scheme_delete.py`；`tests/test_r4_rollout.py`；`tests/test_backend.py`；`109 passed`；`_evidence/forecast-review/regression-ui/ui-audit.png` |

> FR-12、FR-19、FR-20 归属 E-01；FR-27、FR-28（及 FR-05 的通知状态部分）归属 E-02；FR-21 归属 E-03；FR-25、FR-26 归属 E-04。FR-01–FR-28 固定分配、每号只定义一次；按域排列时顺序可与编号顺序不一致，E 编号只标注扩展归属，不重排 FR。

## 4. 扩展能力（E）

### E-01 自动调度与游标、排队初态校正（原 SRS UC6 改编号）

- **自动调度。** 见 FR-19 的定义校验与 FR-20 的执行行为。自动调度限定为单机 SQLite 进程内 worker，不提供多实例锁、独立调度平台或高可用；`daily`/`flood_season` 方案可配置，`manual` 为默认手工模式；调度到期只创建 `queued` 预报，不绕过正常 worker 执行、重试与留痕链路。
- **排队期初态校正。** 见 FR-12。`state0` 严格七键 `WU/WL/WD/S/QS/QI/QG`，均为有限非负值；只允许 `queued` 且未被认领的预报；校正产生新冻结快照，旧快照保留；同键同载荷幂等重放，同键异载荷冲突；工作台详情展示冻结初态与校正记录，值班长可在排队任务详情提交校正。
- **验收口径。** 三种模式登记校验、游标持久化、到期创建、连续成功窗口、等待/阻断/耗尽、重启边界以及初态校正的 RBAC、幂等、旧快照不变性、审计和运行状态冲突均由自动化验证（`tests/test_phase2.py` `ScheduleTests`、`AdjustmentTests`）。

### E-02 监控、健康检查、审计与通知（原 SRS UC7 改编号）

- **每日运行监控与健康检查。** 见 FR-27。`/health` 在依赖异常时如实报告；日监控仅 `inspector`/`admin` 可查询；审计列表仅 `admin` 可查询。
- **审计与日志。** 见 FR-28。业务接口不提供修改或删除审计；审计哈希链可校验；日志无内建轮转，由运维配置；SQLite 文件属主可绕过触发器，系统不宣称外部公证级防篡改。
- **通知。** 见 FR-05：事件驱动通知写入通知箱与 JSONL，可配置 webhook、超时与重试；投递失败展示在健康与通知状态中，不影响已提交业务事务。
- **验收口径。** `/health` 依赖异常如实报告、监控与审计权限、日志不含敏感凭据、审计哈希链校验、通知重试受间隔约束、未配置 webhook 不声称外部送达（`tests/test_day28.py` `AlertAndMonitoringTests`、`InboxAndNotificationTests`；`tests/test_day29.py` `ObservabilityTests`）。

### E-03 受控删除未使用方案（原 SRS UC8 改编号）

- 见 FR-21。权限（仅 `admin`）、可删除条件（活动方案先停用；仅未使用 `draft` 或已停用且无预报/无 `schedule_runs` 的 `inactive`）、引用冲突拒绝、墓碑与审计不可变、幂等重放与错误码由接口与自动化测试覆盖（`tests/test_scheme_delete.py` `SchemeDeletionTests`）。删除不可撤销，原方案、修订、预报、审计与引用保留。

### E-04 认证、会话与四角色最小权限（项目扩展）

- 见 FR-25、FR-26。系统只定义 `admin`、`forecaster`、`chief`、`inspector` 四个角色；除登录、健康探测与静态页面外业务接口需认证；越权返回 `403`；会话令牌签名不可伪造；口令仅存加盐慢哈希；模型服务由内部网络/回环与共享令牌保护，模型请求不含调用方任意可调参数键值、用户身份或数据库连接，运行时参数集版本仅携带已登记且经哈希校验的冻结 YAML 文本与版本引用；日志不输出口令、令牌与认证头。未进行生产渗透测试。

## 5. 非功能需求（NFR）与课件 p14 六类映射

> 课件 p14 六类与 NFR 编号一一对应：**性能 → NFR-01、时效 → NFR-02、可用 → NFR-03、安全 → NFR-04、审计 → NFR-05、可维护 → NFR-06**。下表把课件指标逐条落到 NFR 名下，并标注本项目的实测口径与裁剪边界；不得把未做的生产化能力写成已实现。

| 编号 | 课件六类 | 课件指标 / 要求 | 本系统实现与实测口径 | 裁剪与未验证边界 |
|---|---|---|---|---|
| NFR-01 | 性能 | 单场制作洪水预报 **≤ 5 min** 出结果 | 设计目标（参考 2 vCPU / 4 GB 单任务环境）：异步提交 ≤ 1 s、查询 p95 ≤ 1 s、**40 时段单场端到端 p95 ≤ 10 s**、并发 5 任务不丢不串。本机回环实测（`scripts/r9_load_test.py`）：单场全流程 5 次 `[137, 127, 187, 140, 158]` ms，均值 149 ms、p95 158 ms；并发 5 任务 5/5 成功（总墙钟 500 ms）；应用 RSS 41 MB、应用库 1.1 MB、活动线程 8（见 [_evidence/r9-nfr/](../_evidence/r9-nfr/README.md)） | 本机回环、单次采样，未做参考硬件容量、压力或长稳验收，不作生产 SLA 承诺；课件 ≤ 5 min（UC1 另有“3 min 内出结果”）由更严格的单场 ≤ 10 s 设计目标覆盖，实测远优于该目标，但仍不等同生产上线性能验收。模型为虚拟合成资料 |
| NFR-02 | 时效 | 整点数据 **10 min 内入库**；异常 **5 min 内告警** | 现有实现已具备自动调度入口与运行期巡检：`OperationsWorker` 默认启用，按 `QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS`（默认 5.0 s）轮询收件箱吸收资料批次，导入即质控并生成告警与事件通知；`ScheduleWorker` 默认启用，按 `QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS`（默认 5.0 s）推进到期预报窗口；通知重试间隔 `QINGHE_NOTIFICATION_RETRY_SECONDS`（默认 30 s）受约束 | **裁剪：** 未接入真实遥测或整点采集，资料以“启动导入 + 收件箱人工投放/来报”进入；10 min 入库未做长稳计时验收，仅以轮询周期说明实现方式；5 min 告警已实测：投放异常 CSV → 企业微信群可见约 0.4 秒（见 [_evidence/r8-wecom-latency/](../_evidence/r8-wecom-latency/README.md)）；`ScheduleWorker` 是预报调度而非资料入库，不能混为一线。通知为企业微信群机器人（wecom）、本地 JSONL 与可选 webhook，非短信/政务网关 |
| NFR-03 | 可用 | 可用率 | 单机 SQLite（WAL）+ 进程内 worker；`/health` 区分应用、数据库、参数注册表、模型服务与通知通道；提供 `scripts/backup_restore_drill.py` 单机备份恢复/重启脚本、双服务容器定义与健康检查、数据卷与运行手册；本机/容器黄金路径有验证记录 | **裁剪：** 未做长稳/容量/故障注入验收；无自动定时备份、异地灾备、多节点高可用、分布式队列或生产 APM；不能把脚本级恢复演练写成 SLA |
| NFR-04 | 安全 | 登录鉴权、角色隔离、敏感信息脱敏 | 除登录、健康探测与静态页面外业务接口需认证（`401`）；按 `admin`/`forecaster`/`chief`/`inspector` 最小权限（`403`）；会话令牌签名、TTL 默认 30 min；口令加盐慢哈希（PBKDF2，迭代次数可配）；模型服务内部网络/回环 + 共享令牌；输入校验防注入与越权引用；日志不输出口令、令牌、认证头；契约工具做 RBAC 与信任边界断言 | 未进行生产渗透测试、安全审计或第三方代码审计；模型服务共享令牌与回环边界适用于当前单机/容器部署，不等同于生产零信任架构 |
| NFR-05 | 审计 | 留痕 | 单机 SQLite `audit_logs` 哈希链（`prev_hash`/`entry_hash`）+ 不可变触发器；关键写操作追加操作者/时间/动作/实体/前后状态/请求标识/结果；业务接口无改删审计能力；`verify_audit_chain` 可校验；产品、输入快照、参数集/artifact、预报灰度分配不可变或受触发器保护；更正另立新记录；受控删除写不可变墓碑；参数集登记与灰度启动/调整/晋升/回滚/自动终止均追加审计；关键 JSONL 日志可按 `request_id`/`forecast_id` 关联 | **裁剪：** 无保留期强制、自动归档或清理策略；保留期限由部署方运维负责；SQLite 文件属主级篡改、外部公证级防篡改不在防护承诺内；不等同电子签名或外部独立审计 |
| NFR-06 | 可维护 | 改配置不改代码 | **已配置化：** 绑定地址/端口、日志级别、模型服务 URL、应用/模型数据库路径、日志/通知/收件箱目录、webhook 地址/超时/重试间隔、预报重试次数与退避、各 worker 开关与轮询间隔、会话 TTL、口令迭代次数、引导口令（环境变量，见 RUNBOOK）；监控滚动天数与精度等级阈值环境变量（`QINGHE_MONITORING_ROLLING_DAYS`、`QINGHE_ACCURACY_GRADE_THRESHOLDS`），并在 `configs/qc/rules.yaml` 配置范围/跳变阈值、严重级别与缺测哨兵、在 `configs/warning/thresholds.yaml` 配置超警阈值（可用 `QINGHE_WARNING_THRESHOLDS_PATH` 覆盖），启动时校验非法值；运行期通过 API 管理方案、调度定义、激活/停用/回滚、受控删除、参数集新版本登记与灰度/晋升/回滚；质量门禁：OpenAPI 0.2.0 唯一契约（44 operations / 18 app_writes / 88 schemas / 365 refs）、109 passed / 60 subtests passed、分支综合覆盖率 86%（`--fail-under=80` 通过）、Ruff、契约/文档检查与容器验证入口；正确性与可复现：相同输入/参数/模型版本结果确定，四场黄金回归 `DC_current ≥ DC_reference − 0.01`，不得修改冻结参数/黄金资料/参考值规避 | **裁剪：** 模型版本（模型代码/结构）仅启动时由版本清单只读登记，运行期不注册模型代码/结构；参数集可在运行期提交完整 YAML 登记为新的不可变版本并由管理员灰度/晋升/回滚，但已登记版本的参数值不可修改，也不能通过环境变量或热更新接口改已有版本；灰度仅限参数集版本按任务确定性分桶，无分布式路由或实例蓝绿；“改配置不改代码”限于部署与运行参数、业务配置（方案/调度/参数集版本/灰度）与通知配置，不含模型结构或已冻结参数热改。四场回归为冻结基线结果，验证合成资料上的保持性，不保证未知洪水泛化 |

## 6. 数据、接口与业务约束

- **数据与时间：** 资料时段长固定 6 小时，流域面积 2000 km²，单个事件 40 个时段。6 小时是冻结数值模型 `xaj.model.DT_H` 的时间分辨率，黄金资料、16 参数基线、参考 DC 与事件划分均依赖它，因此作为领域常量保留；质控规则的 `expected_interval_hours: 6.0` 仅在启动时校验一致性，不对用户开放任意修改。业务显示时区为 `Asia/Shanghai`，接口时间戳使用带偏移的 ISO-8601，持久化可为 UTC；时限与调度本地时间按该时区解释。
- **数据模型：** 应用库共 27 张表、28 个不可变触发器（`src/qinghe/storage.py`），另有模型服务独立作业库 `model_jobs`；`flood_warnings` 保存不可删除的超警预警记录（来源预报、级别、阈值、峰值、首超时段与时段数、处置状态、通知渠道）；`param_sets` 复合主键 `(name, version)`，无状态字段，`param_set_artifacts` 保存登记 YAML 原文与 SHA-256（只追加、不可改删）；`version_rollouts` 管理灰度生命周期（`canary`/`promoted`/`rolled_back`），`forecast_rollout_assignments` 为每次命中灰度的预报保存不可改删的分配记录；方案状态为 `draft`/`active`/`inactive`，预报状态 `queued`/`running`/`succeeded`/`failed`，发布状态 `draft`/`returned`/`issued`；调度游标 `waiting`/`exhausted`/`blocked`，调度槽位 `created`/`skipped`。
- **接口契约：** [OpenAPI](../openapi.yaml) 0.2.0 描述 HTTP 操作、角色、幂等头、错误信封与结构，当前共 44 operations、18 app_writes、88 schemas、365 refs；除 `compareForecasts`、`getForecastErrorAnalysis` 与对比相关模型外，新增 `registerParamSet`、`listSchemeRollouts`、`startRollout`、`getRollout`、`listRollouts`、`setRolloutCanary`、`promoteRollout`、`rollbackRollout` 与 `ParamSetRegisterRequest`/`ParamSetRegistration`/`Rollout*` 模型；O2 新增 `listWarnings`、`acknowledgeWarning` 与 `FloodWarning`/`FloodWarningList`/`FloodWarningStatus`/`AcknowledgeWarningRequest` 模型。模型服务是独立进程与数据库，应用只通过受控 HTTP 客户端访问，不静默回退到进程内模型；运行时模型请求携带的 `param_set_yaml` 与 `param_set_sha256` 必须成对且与版本引用一致，模型服务校验后使用。
- **数据完整性：** 应用库通过外键、CHECK 约束与不可变触发器共同保护快照、产品、审计、调度游标与墓碑；枚举转换失败时回滚事务，不无报错忽略损坏的原始数据。
- **幂等与并发：** 需幂等的写命令要求 `Idempotency-Key`；同键同载荷重放首次响应，同键异载荷返回冲突；首次签发、更正、调度创建、初态校正、受控删除、参数集登记、灰度启动/调整/晋升/回滚均在事务中检查引用和状态，并发失败不留不完整数据。
- **只读口径：** 对比、误差分析导出、逐时段 CSV 导出与查询均为只读，不创建任务、不写业务表、不产生产品、不追加审计；起报/回放/签发/更正/校正/删除/方案迁移才产生写操作与留痕。
- **业务时间线：** 资料到达后质控、起报、复核与签发，下一时段滚动生成新预报而不覆盖产品。该节奏是业务流程与演练设计，不是真实预见期、告警时限或生产 SLA 承诺。

## 7. 交付范围与课件对照

### 7.1 必做功能 M1–M5

| 课程项 | 覆盖需求 | 实现内容 | 验证范围与边界 |
|---|---|---|---|
| M1 数据入库与质控 | FR-01、FR-02、FR-03、FR-04、FR-05；NFR-02 | 批次/观测导入、收件箱来报、六类质控规则、告警确认、事件通知、审计 | 自动化与 HTTP 路径覆盖；虚拟教学资料与手工投放/收件箱轮询，不含真实遥测接入或第三方消息送达 |
| M2 预报流水线 | FR-06、FR-07、FR-08、FR-20；NFR-01、NFR-02 | 独立模型服务、手工起报、`daily`/`flood_season` 调度、异步 worker、有界重试 | 本机双进程 HTTP、自动化与本地容器 HTTP 验证；调度限定单机 worker |
| M3 结果管理 | FR-09、FR-10、FR-11、FR-13、FR-14；NFR-01 | 列表/详情、过程线、实测叠加、指标、回放、逐时段 CSV 导出、只读对比与误差分析 CSV 导出 | 自动化、HTTP 与无头 Edge 覆盖：课程 UC3 流程 `checks=23 screenshots=1`，基础工作台回归 `checks=42 screenshots=9`；指标基于合成资料 |
| M4 方案管理 | FR-15、FR-16、FR-17、FR-18、FR-19、FR-21、FR-12；NFR-06 | 模型版本只读登记、参数集版本启动/运行期登记（只追加、哈希冻结）、方案创建/激活/停用/回滚、参数集版本灰度/晋升/回滚（按任务稳定分桶）、调度定义、排队初态校正、受控删除 | 自动化 109 项与契约覆盖（`tests/test_r4_rollout.py` 等）；参数集版本登记与灰度/回滚为后端自动化与契约验证，未纳入真实浏览器点击验收；调度/初态/删除控件浏览器与容器 HTTP 验证记录 |
| M5 留痕 | FR-04、FR-22、FR-23、FR-24、FR-28；NFR-05 | 不可变快照与产品、版本引用、状态机、哈希链审计、更正链、事件通知 | 自动化和 HTTP 路径验证；属应用级可追溯，不等同电子签名或外部独立审计 |

### 7.2 选做功能 O1–O4（课件原义）

| 编号 | 课件原义 | 状态 | 本系统实现或裁剪说明 |
|---|---|---|---|
| O1 | 实时校正 | **未实现** | 未实现按实测自动滚动校正；已有的是 E-01 排队期初态人工校正（仅 `chief` 对 `queued` 预报提交七键 `state0` 并留痕），不等同实时校正 |
| O2 | 预警推送：超警自动判别 + 消息通知 | **已实现** | FR-05：预报成功时在同一事务内将模拟流量过程与 `configs/warning/thresholds.yaml` 的可配置阈值比较，达到最高超阈值级别生成 `flood_warnings` 并写入 `notifications(flood_warning)`，沿用本地 JSONL / webhook / 企业微信群机器人投递、重试与失败可见；所有角色可查、巡检员可确认并审计；阈值变更无需改代码。裁剪：判别对象为合成资料上的预报模拟流量，不含外部应急联动系统或短信网关，不基于实测水位自动判别 |
| O3 | 集合预报 | **未实现** | 每次起报为单一确定性模型运行，无集合成员、概率产品与集合统计 |
| O4 | Web 界面（基础工作台） | **已交付** | 原生 HTML/CSS/JS 工作台：登录、方案、起报/回放、预报详情与过程线、对比区、“导出 CSV”“导出误差分析 CSV”、退回/签发/更正、告警确认、监控、审计、管理员删除入口；证据见 `_evidence/forecast-review/`；未做可访问性、跨浏览器矩阵或完整 1366×768 响应式验收 |

### 7.3 验证结论

全量自动化 109 passed、60 subtests passed、0 failed、0 skipped；OpenAPI 契约 44 operations / 18 app_writes / 88 schemas / 365 refs；分支综合覆盖率 86%（`--fail-under=80` 通过）；Ruff 通过；无头 Edge 与容器 HTTP 验证通过；四场冻结回归 4/4 通过。验证边界：未做生产环境容量、长稳、故障注入或第三方安全审计；99.9% 可用率与五年留存不属于验收范围，详见[测试报告](测试报告.md)与[交付说明](DELIVERY.md)。

## 8. 追溯矩阵（课件要求 → FR/NFR/E → 实现 → 测试 → 证据）

| 课件要求 | FR/NFR/E 编号 | 设计/实现位置（真实文件/函数/表） | 测试文件/用例 | 证据路径 |
|---|---|---|---|---|
| UC1 制作洪水预报（预报员） | FR-06、FR-07、FR-08、FR-10、FR-11；NFR-01 | `src/qinghe/api.py` `create_forecast`；`src/qinghe/forecasting.py` `create_forecast`、`claim_next_forecast`、`mark_forecast_succeeded`、`mark_forecast_failed`；`src/qinghe/forecast_worker.py`；`src/qinghe/model_service.py`；`input_snapshots`、`forecasts`、`forecast_points`、`forecast_metrics` | `tests/test_day27.py` `ForecastSuccessTests`、`ForecastFailureTests`；`tests/test_day29.py` `RetryForecastTests`；`tests/test_engine.py`、`tests/test_water_balance.py` | `report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-e2e.json`（checks=42 screenshots=9） |
| UC2 签发预报产品（值班长） | FR-22、FR-23、FR-24、FR-05；NFR-05 | `src/qinghe/api.py` `return_forecast`、`issue_product`、`get_forecast_product`、`get_product`；`src/qinghe/products.py`；`src/qinghe/notifications.py` `enqueue_product_notification`；`products`、`notifications`、`audit_logs` | `tests/test_day28.py` `ProductWorkflowTests`、`InboxAndNotificationTests`；`tests/test_backend.py` | `report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-product-issued.png`、`ui-product-corrected.png` |
| UC3 历史场次复盘（预报员） | FR-09、FR-10、FR-11、FR-13、FR-14；NFR-01 | `src/qinghe/api.py` `replay_forecast`、`get_forecast_export`、`compare_forecasts`、`get_forecast_error_analysis`；`src/qinghe/forecasting.py` `replay_forecast`、`export_forecast_csv`、`compare_forecasts`、`export_forecast_error_analysis_csv`；`web/index.html` 对比区与导出按钮 | `tests/test_uc3_review.py` 5 项；`tests/test_day27.py`；`scripts/ui_smoke_uc3_review.mjs` | `report/build/uc4-pytest.log`、`_evidence/forecast-review/ui-e2e.json`；`_evidence/forecast-review/ui-e2e.json`（checks=23 screenshots=1）、`ui-forecast-compare.png` |
| UC4 管理模型与参数（管理员） | FR-15、FR-16、FR-17、FR-18、FR-19、FR-21、FR-12；E-01、E-03、E-04；NFR-06 | `src/qinghe/security.py` `bootstrap_application`、`_register_param_sets`、`_register_model_version`；`src/qinghe/registry.py` `verify_registered_param_set`、`verify_all_registered_param_sets`；`src/qinghe/rollout.py` `register_param_set`、`start_rollout`、`change_canary_percent`、`promote_rollout`、`rollback_rollout`、`resolve_forecast_versions`；`src/qinghe/governance.py` `create_scheme`、`transition_scheme`、`_abort_open_rollouts`、`delete_scheme`、`scheme_view`；`src/qinghe/scheduler.py` `run_schedule_tick`；`src/qinghe/model_service.py` `validate_model_references`、`_simulate_job`；`param_sets`、`param_set_artifacts`、`model_versions`、`version_rollouts`、`forecast_rollout_assignments`、`schemes`、`scheme_revisions`、`scheme_deletions`、`scheme_schedules` | `tests/test_r4_rollout.py` `RolloutApiTests` 4 项；`tests/test_day27.py` `SchemeGovernanceTests`；`tests/test_phase2.py` `ScheduleTests`、`AdjustmentTests`；`tests/test_scheme_delete.py` `SchemeDeletionTests`；`tests/test_backend.py` | `report/build/uc4-pytest.log`（109 passed / 60 subtests）；`report/build/uc4-contract.log`（42/17/84/348，RBAC 通过）；`_evidence/forecast-review/regression-ui/ui-schemes.png` |
| UC5 数据质量巡检（系统自动） | FR-01、FR-02、FR-03、FR-04、FR-05、FR-27；E-02；NFR-02 | `src/qinghe/storage.py` `evaluate_golden_csv`、`import_golden_event`、`import_all_golden`、`import_qc_samples`；`src/qinghe/operations_worker.py` `OperationsWorker._scan_inbox`；`src/qinghe/qc.py` `acknowledge_alert`、`get_daily_monitoring`；`src/qinghe/notifications.py` `dispatch_notifications`；`data_batches`、`observations`、`qc_alerts`、`notifications` | `tests/test_day28.py` `AlertAndMonitoringTests`、`InboxAndNotificationTests`；`tests/test_day29.py` `ObservabilityTests`；`tests/test_backend.py` | `report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-alerts-acknowledged.png`、`ui-monitoring.png` |
| M1–M5（p44 必做功能） | FR-01、FR-02、FR-03、FR-04、FR-05、FR-06、FR-07、FR-08、FR-09、FR-10、FR-11、FR-12、FR-13、FR-14、FR-15、FR-16、FR-17、FR-18、FR-19、FR-20、FR-21、FR-22、FR-23、FR-24、FR-28；E-01、E-02、E-03、E-04；NFR-01、NFR-02、NFR-03、NFR-04、NFR-05、NFR-06 | 见 7.1 与第 3 章各 FR 行 | `tests/test_*.py` 全部 109 项 + 60 子测试；`scripts/ui_smoke_*.mjs`；`tools/validate_contract.py` | `report/build/uc4-pytest.log`、`uc4-contract.log`；`report/build/uc4-pytest.log`；`_evidence/forecast-review/ui-e2e.json`、`ui-forecast-compare.png`、`regression-ui/`（浏览器验证证据） |
| E-01 自动调度与游标/排队初态校正（项目扩展） | FR-20、FR-12；E-01；NFR-02、NFR-03 | `src/qinghe/scheduler.py` `next_due_after`、`run_schedule_tick`、`ScheduleWorker`；`src/qinghe/adjustments.py`；`scheme_schedules`、`schedule_runs`、`initial_state_adjustments` | `tests/test_phase2.py` `ScheduleTests`、`AdjustmentTests`、`LegacyMigrationTests`；`tests/test_uc3_review.py` | `report/build/uc4-pytest.log`；`_evidence/scheduled-forecast-increment/README.md`；`_evidence/forecast-review/regression-ui/ui-e2e.json` |
| E-02 监控、健康检查、审计与通知（项目扩展） | FR-27、FR-28、FR-05；E-02；NFR-02、NFR-03、NFR-05 | `src/qinghe/observability.py`；`src/qinghe/qc.py` `acknowledge_alert`、`get_daily_monitoring`；`src/qinghe/notifications.py` `ensure_alert_notifications`、`enqueue_product_notification`、`enqueue_forecast_failed_notification`、`dispatch_notifications`；`src/qinghe/governance.py` `append_audit`、`verify_audit_chain`、`list_audit_logs`；`audit_logs`、`notifications` 表 | `tests/test_day27.py`（健康检查）；`tests/test_day28.py` `AlertAndMonitoringTests`、`InboxAndNotificationTests`；`tests/test_day29.py` `ObservabilityTests`、`RetryForecastTests` | `report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-monitoring.png`、`ui-alerts-acknowledged.png`、`ui-audit.png` |
| E-03 受控删除未使用方案（项目扩展，原 SRS UC8） | FR-21；E-03；NFR-05 | `src/qinghe/governance.py`；`src/qinghe/api.py` `require_roles`、`get_scheme_schedule`；`scheme_deletions`、`audit_logs` 表与不可变触发器 | `tests/test_scheme_delete.py` `SchemeDeletionTests`；`tests/test_backend.py` | `report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-schemes.png` |
| E-04 认证、会话与四角色最小权限（项目扩展） | FR-25、FR-26；E-04；NFR-04 | `src/qinghe/security.py` `bootstrap_application`、`create_session`、`hash_password`、`verify_password`、`hash_session_token`；`src/qinghe/api.py` `login`、`current_user`、`logout`、`require_roles`；`tools/validate_contract.py`；`users`、`sessions` 表 | `tests/test_day27.py`、`tests/test_day28.py`、`tests/test_phase2.py`、`tests/test_uc3_review.py`、`tests/test_r4_rollout.py`（admin 写/只读边界与未认证/越权）；`tests/test_backend.py` | `report/build/uc4-pytest.log`；`report/build/uc4-contract.log`；`_evidence/forecast-review/regression-ui/ui-e2e.json` |
| O1 实时校正 | 未实现（裁剪）；相近能力为 E-01/FR-12（人工排队期初态校正） | `src/qinghe/adjustments.py`；`initial_state_adjustments` | `tests/test_phase2.py` `AdjustmentTests`（仅人工校正） | `report/build/uc4-pytest.log`；[测试报告](测试报告.md) 未实现功能段 |
| O2 预警推送：超警自动判别 + 消息通知 | FR-05；O2；NFR-06 | `src/qinghe/warnings.py` `evaluate_forecast_warnings`、`list_warnings`、`acknowledge_warning`；`src/qinghe/notifications.py` `enqueue_flood_warning_notification`、`format_wecom_message`；`src/qinghe/forecasting.py` `mark_forecast_succeeded`；`configs/warning/thresholds.yaml`；`flood_warnings`、`notifications` 表 | `tests/test_o2_warning.py` 6 项；`tests/test_day28.py` `InboxAndNotificationTests` | `report/build/uc4-pytest.log`；[测试报告](测试报告.md) O2 段 |
| O3 集合预报 | 未实现（裁剪） | 无 | 无 | [测试报告](测试报告.md) 未实现功能段 |
| O4 Web 界面（基础工作台） | FR-01、FR-10、FR-11、FR-13、FR-14、FR-17、FR-18、FR-21、FR-27、FR-28；E-04 | `web/index.html`；`scripts/ui_smoke_day28.mjs`、`scripts/ui_smoke_uc3_review.mjs` | 无头 Edge 端到端脚本：课程 UC3 流程 `checks=23 screenshots=1`；基础工作台回归 `checks=42 screenshots=9` | `_evidence/forecast-review/ui-e2e.json`、`ui-forecast-compare.png`；`_evidence/forecast-review/regression-ui/ui-e2e.json` 与 9 张 png；`_evidence/forecast-review/ui-e2e.json`、`uc3-ui-regression.log` |
| 性能（p14） | NFR-01 | 异步 worker、SQLite 索引、独立模型服务；`scripts/smoke_http.py` | `tests/test_day27.py`（异步受理）；脚本级耗时观测 | [测试报告](测试报告.md) 性能口径与边界；未做参考环境容量验收 |
| 时效（p14） | NFR-02 | `src/qinghe/settings.py` 默认轮询间隔；`OperationsWorker`、`ScheduleWorker`、`dispatch_notifications` | `tests/test_day28.py` `InboxAndNotificationTests`；`tests/test_phase2.py` `ScheduleTests` | `report/build/uc4-pytest.log`；`_evidence/forecast-review/README.md` 复跑命令 |
| 可用（p14） | NFR-03 | `src/qinghe/observability.py`；`scripts/backup_restore_drill.py`；`compose.yaml` | `tests/test_deploy_assets.py`；`tests/test_day29.py` `ObservabilityTests`；备份恢复演练 | `_evidence/post-delivery-revalidation/README.md`；[测试报告](测试报告.md) |
| 安全（p14） | NFR-04 | `src/qinghe/security.py`；`src/qinghe/api.py` `require_roles`；`src/qinghe/rollout.py` 的管理员写路径；`src/qinghe/model_service.py` 的运行时 YAML 哈希校验；`tools/validate_contract.py` | `tests/test_backend.py`；`tests/test_day27.py`、`tests/test_day28.py`、`tests/test_phase2.py`、`tests/test_uc3_review.py`、`tests/test_r4_rollout.py` | `report/build/uc4-contract.log`（42/17/84/348；RBAC 通过）；`report/build/uc4-pytest.log`（109 passed） |
| 审计（p14） | NFR-05 | `src/qinghe/governance.py` `append_audit`、`verify_audit_chain`；`src/qinghe/rollout.py` 的登记/灰度审计动作；`audit_logs` 表与不可变触发器；`param_sets`/`param_set_artifacts`/`forecast_rollout_assignments`/`products` 不可变 | `tests/test_day29.py` `ObservabilityTests`；`tests/test_backend.py`；`tests/test_scheme_delete.py`；`tests/test_r4_rollout.py` | `report/build/uc4-pytest.log`；`_evidence/forecast-review/regression-ui/ui-audit.png` |
| 可维护（p14） | NFR-06 | `tools/validate_contract.py`、`tools/check_docs.py`、`pyproject`/覆盖率门禁、`Dockerfile`、`compose.yaml`、`.github/workflows/ci.yml` | `tests/test_deploy_assets.py`；自动化 109 项 + 60 子测试；分支综合覆盖率 86% | `report/build/uc4-pytest.log`、`uc4-contract.log`；[测试报告](测试报告.md)，覆盖率 86%（`--fail-under=80` 通过） |

## 9. 需求变更与维护

本文件为 v1.2 需求基线。变更需求时须同步评估并更新契约、领域模型、实现、测试、报告、运行手册与版本号，在提交中记录理由；不得仅修改文档将未实现或未验证的能力标记为通过。原始运行记录只作为验证证据，不替代本文件的需求定义。

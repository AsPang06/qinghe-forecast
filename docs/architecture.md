# 青河流域洪水预报系统（二期）总体架构

> QH-ARC-001 · v0.1（冻结）· 基线建立阶段。目标架构，不是已部署声明。相关：[SRS](SRS.md)、[领域模型](domain-model.md)、[OpenAPI](../openapi.yaml)、[ADR](adr/)。

## 1. 目标与约束

架构把一期不可替代的数值内核放进**可替换、可审计的工程外壳**：预报过程可复现、失败可见、签发不可抵赖、运行可巡检。系统规模是教学/小流域值班，不强加微服务与集群；默认单机 Docker Compose 可复现部署。架构原则：**单向分层依赖；不可变事实；显式版本；失败关闭；外部效果可替换（端口/适配器）**。不以牺牲科学可追溯性换取页面开发速度。

## 2. 五层逻辑架构

![系统五层架构](diagrams/architecture.png)

| 层 | 组件（目标代码归属） | 只负责 | 明确不做 |
|---|---|---|---|
| L1 展示层 | 原生 HTML/CSS/JS、ECharts 水文图、登录/预报/方案/监控/审计/质控页面 | 渲染、表单初校验、显示服务状态与错误 | 不连数据库，不算 DC，不嵌入参数真值，不自行判定签发权限 |
| L2 应用层 | FastAPI 路由/控制器、Pydantic 请求响应模型、认证会话、RBAC 策略、幂等、请求 ID、错误映射、依赖装配 | 将 HTTP 转为用例调用，鉴权/参数/状态码/事务边界 | 不写 SQL，不实现率定或数值步骤，不绕过服务规则 |
| L3 服务层 | `ForecastService`、`SchemeService`、`QcService`、`ProductService`、`AuditService`、`MonitoringService`；数值引擎端口 | 领域不变式、状态机、事务编排、快照规范序列化、版本绑定 | 不依赖 FastAPI Request，不直接拼 HTML；调用下层协议而非具体基础设施 |
| L4 数据层 | Repository/UoW、SQLite schema/migrations、只读参数集注册表、文件产物/导出存储 | 持久化与原子事务、约束与条件更新、查询投影 | 不决定“能否签发”；不篡改原始数据或产品内容 |
| L5 接入层 | CSV/文件导入与行级解析适配、时钟/ID、日志、调度触发、模型服务 HTTP 客户端、只读配置加载 | 把外部 I/O 转为内部接口；超时、有限重试、指纹 | 不承载业务规则；失败必须上报而非静默吞掉 |

**依赖规则。** 源码导入方向只能 L1→L2→L3→L4→L5（以及同层接口）；上层通过构造注入获得下层协议。禁止 L4/L5 反向导入路由，禁止浏览器直连模型服务或数据库。横切关注点（配置、时钟、日志）由下层提供纯接口给上层使用，不反向调用业务服务。CI 可用导入方向检查/评审清单维护；发现反向依赖应在合并前移除。模型数值内核 `xaj` 是 L5 适配器背后的纯计算组件，不依赖业务层，可单元测试。

## 3. 部署单元与调用边界

```mermaid
flowchart LR
  U[浏览器] -->|HTTPS/JSON :8000| APP["应用服务 FastAPI<br/>L1 静态 + L2–L4 + L5 适配"]
  APP -->|持久业务事务| DB[(SQLite 卷<br/>WAL + foreign_keys)]
  APP -->|只读配置| CFG[参数集 YAML / 清单<br/>Git 管理]
  APP -->|内部令牌<br/>:8001 JSON 异步任务| MS["模型服务 FastAPI<br/>作业 API + xaj 内核"]
  MS -->|只读参数版本| CFG
  MS -->|作业/结果卷| MDB[(模型作业 SQLite)]
  SCH[调度触发器] -->|内部调用服务| APP
  OBS[巡检员] --> MON[健康/审计/告警只读视图]
  MON --> APP
```

- **两个进程，两个数据库卷。** 应用服务掌握用户、方案、预报、产品与审计事实；模型服务独立部署 8001，其 `ModelRunRequest` 顶层仅 `request_id`（服务间请求号，同时作为模型侧幂等键，8–128 字符）、`basin`（当前常量 `qinghe`）、`params{model, model_version, param_set, param_set_version}` 与 `input{rain_mm[], evap_mm[], state0}`。`rain_mm`、`evap_mm` 为等长且 1–10000 项的非负有限数列；`state0` 是 `input` 内的新安江七状态对象，必填 `WU/WL/WD/S`，`QS/QI/QG` 可省略并由引擎默认置 0，显式提供时须为非负有限数。**绝不接收原始参数数值**，而是按名称/版本从只读 Git 配置解析；输入和模型引用均有 `additionalProperties:false` 白名单。模型服务输出 job_id、状态、过程数组与错误，不直接写应用业务库，不知道用户/产品。这样可独立压测/替换模型，而签发与审计仍受应用事务保护。代价见 [ADR-0001](adr/0001-modular-monolith-and-model-service.md)。
- **异步契约。** 应用创建 `forecasts` 草稿行后立即返回 202 任务编号；后台执行器领取任务、冻结/复用输入快照、调用模型服务 `POST /api/v1/models/xaj/run`，轮询 `GET /api/v1/models/xaj/jobs/{job_id}`（完整契约见 OpenAPI；最终可事件驱动，但同一状态机）。模型服务返回完整结果后，应用服务在同一事务校验长度/有限数、写 `forecast_points`/`forecast_metrics`、置 `task_status=succeeded`、写审计。异常/超时进入 `failed` 并可重试；部分数组不得提交为成功。轮询退避与超时可配置，模型调用不做无限自动重试。
- **端口/适配器。** `ModelEnginePort` 在服务层定义；测试可用确定性 Fake 适配器验证业务状态机，生产用 HTTP 适配器访问独立模型服务。`xaj` 引擎包目前已完成迁移，HTTP 服务、客户端与持久排队是后续里程碑，不在基线建立阶段声称完成。
- **部署边界。** 已交付的 Compose 含 `backend` 与 `model-service` 两个服务：backend 仅绑定宿主回环 `127.0.0.1:8000`（对外部署前仍须接 TLS 反向代理），模型服务只在内部网络暴露 `8001`；命名卷 `app-data`、`model-data` 分别持久化两库与运行数据，容器根文件系统只读、运行用户 UID/GID 10001、丢弃全部能力。健康检查分别报告进程与依赖（数据库、参数注册表、真实模型服务、通知投递），不用模型健康充当整站健康。在 Windows 11 + Docker Desktop 4.103.0（WSL2 后端，Engine 29.10.2，Compose v5.8.1）实际构建并启动两服务 `healthy`，对 Compose 服务实跑 HTTP 黄金路径 `pass=true`；证据见 [`_evidence/model-service-containerization`](../_evidence/model-service-containerization/README.md)。容器路线未重新驱动无头 Edge，远端 CI/生产反向代理未验收。

## 4. 关键流程与业务一致性

![从资料到签发产品的可审计流程](diagrams/business-flow.png)

### 4.1 回放/预报主流程（UC1、UC3）

1. 应用层验证令牌/角色/请求体；`POST /api/v1/forecasts` 带幂等键。服务确认方案存在、参数/模型登记哈希与冻结基线一致、场次或时间窗可用且 P1 阻断告警已澄清，登记 `input_snapshots`（规范化数组、初值与来源批次）。排队记录/审计与幂等键同事务写入，返回 202。
2. 执行器以条件更新领取任务（`queued→running`）；按快照、方案修订、参数版本、模型版本生成执行清单。回放沿用原预报的快照和版本，而非当前活动方案。模型调用失败则脱敏记录错误并标 `failed`。
3. 成功时在单事务保存逐时段点集、标量指标（无实测为 null+原因）、末状态与完成审计。前端轮询或刷新详情：quey 图雨量倒挂、实测/模拟过程线、指标表和版本/快照指纹；预测时无实测曲线与误差项显示 NA。
4. 相同快照+参数+模型再次运行应与留存数组一致；`POST /forecasts/{id}/replay` 新建任务并写 `replay_of_forecast_id`，不覆盖旧行。差异排查先查版本/输入指纹/浮点环境，不能直接改基线。

### 4.2 复核与签发（UC5）

值班长 GET 草稿详情/预览（未签发产品 GET 返回 409）；退回写 `returned` 与意见/审计，草稿不可再签发。`POST /forecasts/{forecast_id}/issue` 的 `IssueProductRequest` 必填 `opinion`（2–2000 字符），可选 `supersedes_product_id`（非空字符串，首次签发省略）；退回仍用只含 `opinion` 的 `ReviewRequest`，不能携带更正引用。

普通签发：应用层校验 `chief` → 服务事务重读任务必须 `succeeded`、`publish_status=draft`、未签发且无 P1 未澄清阻断 → 生成冻结 `content_json`/`content_sha256`（包含签发人、签发时间、意见、`supersedes_product_id`、方案/参数/模型版本、快照指纹、过程线与指标）→ 插入唯一 `products`（普通件引用为 null）→ 将预报标 `issued` → 追加 `PRODUCT_ISSUED` 审计 → 提交后返回产品。

更正签发：值班长通过新预报（新建或重跑产生的另一条 `succeeded` 草稿）调用同一入口并填写 `supersedes_product_id`。事务内重新读取目标，要求它存在且已签发（否则 404 `RESOURCE_NOT_FOUND`）、同流域且不是本预报的产品（否则 409 `CORRECTION_TARGET_INVALID`）、尚未被任何产品指向（否则 409 `PRODUCT_ALREADY_SUPERSEDED`）。插入新产品时把该引用写入顶层和 `content` 并纳入哈希，记录 `PRODUCT_CORRECTION_ISSUED`（实体为新 `product_id`，详情含被更正产品与原预报）；新预报标 `issued`，原预报/产品不更新。`products.supersedes_product_id` 的部分唯一索引 `WHERE supersedes_product_id IS NOT NULL` 保证每个目标至多一个直接后继，两个并发更正只有一个提交成功，另一个约束冲突映射为 `PRODUCT_ALREADY_SUPERSEDED`；要继续更正必须指向当前链尾。任何环节失败全回滚，原产品字节与哈希不变。相同幂等键同载荷只回首次产品（即使其目标后来被继续更正），不产生第二份；已签发预报换幂等键仍为 409 `PRODUCT_ALREADY_EXISTS`。产品查询/导出只读冻结 JSON，不原地写“已更正”标记。

### 4.3 资料质控和告警（UC4）

CSV 适配器按字节校验 UTF-8/表头/行数并保存来源与 SHA-256；QC 服务在原始层产生问题记录，**不修改原始值**。缺测（空/-999）、负值、乱序/间隔异常等生成 `qc_alerts`；应用事务将 P1 批设置隔离并阻止进入正式计算。通知适配器（演示用结构化值班日志/本地通知 sink 可替换）在 300 s 内投递并回写 `notified_at`；未送达有重试/监控，不伪写已通知。巡检员确认只改变告警工作流并留痕。当前已有引擎校验器及四份样本回归，HTTP/通知闭环仍是后续工作。

### 4.4 方案激活/回滚（UC2）

登记时验证参数集哈希、模型版本及调度模式，定义字段此后不可改。激活命令事务：锁定/条件读当前活动方案 → 旧方案 `inactive`、新方案 `active` 且修订+1 → 计算动作（曾激活过为 `SCHEME_ROLLED_BACK`，否则 `SCHEME_ACTIVATED`）→ 追加原因/前后修订审计；单活动唯一索引作最后防线。回滚即重新激活旧定义，不复制不改写。停用同理留 `SCHEME_DEACTIVATED`。

## 5. 技术栈、数据与配置

| 选择 | 理由 | 代价与控制 |
|---|---|---|
| Python 3.12、FastAPI、Pydantic v2 | 与一期 numpy 引擎同语言；类型契约与自动 OpenAPI；异步 I/O | 需显式一致错误处理器覆盖 422/500；运行依赖锁版本由 requirements 记录 |
| SQLite（WAL、foreign_keys=ON） | 单机零运维、事务满足审计/唯一约束；测试便捷 | 单写者、备份/并行限制；见 [ADR-0002](adr/0002-sqlite-wal-and-transactional-audit.md)，规模不匹配时再迁移 |
| 原生 HTML/CSS/JS + 本地 ECharts | 无前端构建链、教学可读、水文图现成 | 手写状态与可访问性成本高；模块化、契约测试、固定依赖版本 |
| Git 管理参数集 YAML | 科学参数可评审、diff、哈希可重现；避免 UI 改参数 | 发布需显式登记版本；运行不热改 YAML；见 [ADR-0004](adr/0004-frozen-parameters-golden-data-and-replay.md) |
| 独立模型服务 + 异步作业 | 数值与业务解耦、可单独测试/扩容 | 两进程一致性与重试复杂度；幂等、状态对账、集成测试 |
| numpy 纯计算内核 | 一期 57 项测试/率定成果可追溯，低依赖 | 现有马斯京根分段续算限制需在滚动预报验收中处理，不假定无缝 |
| Docker Compose、GitHub Actions | 本地一键复现与每次提交自动门禁 | Docker Compose 已在本机 Windows 11 + Docker Desktop/WSL2 实跑（两服务 healthy，真实 HTTP 黄金路径 PASS，见 `_evidence/model-service-containerization`）；尚未配置/运行远端 CI，只报告实际验证，不虚构流水线通过 |

**资料分层。** Git 黄金只读源（event CSV、basin、index、参数初值、一期证据）→ 导入批与原始观测（SQLite）→ 快照（规范化 JSON/数组）→ 派生过程点/指标/产品（SQLite）→ 导出文件。黄金由 manifest SHA-256 锚定；数据库缓存不是事实来源。参数集、模型版本、方案定义、快照、产品、审计为不可变事实；只有任务状态、方案状态、告警确认可经服务命令迁移。

## 6. 安全、可靠性与可观测设计

- **身份权限。** 登录口令以随机盐 PBKDF2/bcrypt 等慢哈希保存；短期会话令牌/HttpOnly Cookie 可撤销；高风险写接口要求幂等键与同源保护；Pydantic 白名单拒绝额外字段。角色矩阵以 SRS §2/AC2/AC5 的可测试 403 为准。模型服务只收内部服务令牌；日志屏蔽口令/token/堆栈敏感片段。
- **事务与一致性。** 应用服务的状态迁移、结果落库、幂等记录、审计共用 UnitOfWork。SQLite `BEGIN IMMEDIATE` 或等效写串行保护激活/签发临界区；方案单活动部分唯一索引、产品 `forecast_id UNIQUE`、更正后继部分唯一索引 `UNIQUE(supersedes_product_id) WHERE supersedes_product_id IS NOT NULL`、条件更新受影响行数校验共同防止竞态双写。幂等命中先于重新评估新的状态变更；首次提交的整个响应（含产品 ID、引用和哈希）原样重放，但若首次事务回滚则不留下幂等成功记录。允许重新轮询/重试的调用必须幂等。
- **备份恢复。** 定期 SQLite 在线备份（backup API/安全快照）到独立卷，保留版本与校验和；恢复演练覆盖“签发行在/审计在/未签发无产品伪造”。备份文件不当明文秘密库分发。最终实现与演练结果另存证据。
- **监控巡检。** `/health` 显示应用存活性与 DB/模型/配置依赖；每日指标从业务事实按 Asia/Shanghai 日历聚合：资料到达率、缺测数、预报总数/成功率、平均耗时、滚动 DC；只读仪表盘/接口供巡检员。结构化日志带 request_id/forecast_id/product_id，错误用统一代码。
- **测试策略。** 单元：参数/哈希/状态机/权限/签发事务/DC 边界；契约：OpenAPI 校验、错误格式、角色 403、409 场景；集成：四场黄金回归、异步成功与失败、幂等重发、恢复后查询、质控样本/告警留痕；前端 E2E 与部署冒烟在后续里程碑。**更正验收用例（待实现时执行）**：首次签发引用省略/为 null 且只写 `PRODUCT_ISSUED`；新预报更正后新产品指向链尾、`content.supersedes_product_id` 与哈希一致、动作为 `PRODUCT_CORRECTION_ISSUED`，原产品逐字节与 SHA-256 不变；目标 unknown/unissued→404，跨流域/同预报→409 `CORRECTION_TARGET_INVALID`，再次指向已替代件→409 `PRODUCT_ALREADY_SUPERSEDED`；两个不同预报并发更正同一目标仅一个提交成功且只留对应审计；同键同载荷（含更正）返回原产品且不重复写审计，同键异载荷→409；最终应从原产品沿 `supersedes_product_id` 查出唯一线性链并定位到每个新预报。当前已验证范围见 `_evidence/baseline-establishment/` 与根 README，不把后续项目标为通过。

## 7. 代码与部署演进的目录映射

```text
qinghe-forecast/
  openapi.yaml                 接口唯一契约（本基线）
  configs/params/qinghe/       Git 冻结参数集（calib-2023A、initial-v0）
  data/golden/                 黄金资料、参数来源、一期证据、manifest、基线
  src/xaj/                     一期数值内核 model/metrics/validator
  src/qinghe/                  领域模型与后续服务；建议后续拆 api/ services/ repositories/ adapters/
  scripts/ tests/              可重复构建/回归与自动测试；tests/data/qc 四样本
  docs/                        需求/领域/架构/ADR/图示/每日记录
  report/                      总报告源与生成脚本
  _evidence/baseline-establishment/        该阶段真实命令输出（不是最终系统验收全集）
```

后续阶段在冻结契约下填充 L2–L5 和前端，不改变本文件的依赖方向；确有架构变化必须新增/修订 ADR 并更新 OpenAPI 版本。基线阶段、已验证命令与未做事项见 [README](../README.md)。

## 交付后执行状态注记（交付后补强阶段追加）

> 本文是冻结的 v0.1 架构基线，以上“尚未配置/运行远端 CI”“最终实现与演练结果另存证据”等是当时状态，原文保留作历史。以下仅追加 v2.0 交付后的实际执行，不改变分层、数据所有权、服务边界或任何设计决策。

- **远端 CI 已运行并扩展为两类作业。** `.github/workflows/ci.yml` 在 GitHub 托管 Linux runner 上执行 `verify`（既有质量门禁，加隔离备份恢复演练）和新作业 `container-build-and-http`。提交 `0b7340d…` 的 [run 52116585695](https://github.com/AsPang06/qinghe-forecast/actions/runs/52116585695) `completed/success`；此前仅 `verify` 的远端质量门禁也已通过。该事实收窄第 5 节表中“尚未运行远端 CI”的旧口径，不改写 v2.0 验收当时未引用远端 CI 的历史。
- **容器干净构建的边界已由托管 runner 补强。** `container-build-and-http` 在全新托管 runner 中先移除同名镜像，再执行 `docker compose build --no-cache`，实际从 Docker Hub 拉取固定摘要的 Python 基镜像并构建两服务；Compose 两服务 `healthy`，真实回环 HTTP E2E `pass=true`，5.884 s。此前本机 Windows Docker Desktop 到 Docker Hub 失败、随后以本地旧镜像离线增量实跑的记录各自保留；托管 Linux runner 成功不等于本机联网构建成功，也不是生产容量/高可用验证。
- **备份恢复由脚本走向可重复 CI 演练。** `verify` 先以原生双进程生成来源快照，再运行单机隔离脚本：双 SQLite 备份、独立目录恢复、读历史、新增业务、停止并重启复核。run `52116585695` 实测 `pass=true`、6.982 s，审计 15→18 条、最终完整性/外键/哈希链 OK、通知 8 行。它验证所实现的恢复路径，不是自动定时生产备份、跨资产同步事务、异地灾备、RPO/RTO 或高可用。
- **仍保留的架构边界。** 单机 SQLite 单实例、单写者、进程内健康快照、有界模型重试均未改变；生产 TLS/反向代理、容量与长稳、多节点灾备、跨浏览器/安全测试、外部通知通道尚未验收。无头 Edge UI 未在此次 CI 重跑。完整命令、原始 JSON、日志节选与哈希见[闭环补强记录](../_evidence/post-delivery-hardening/README.md)和[远端 CI 归档](../_evidence/post-delivery-hardening/remote-ci/README.md)。

## 交付后功能增量注记（功能增量阶段，v0.2.0）

> 以上基线保留；以下只补记本地增量实现，不重构冻结分层或数据所有权，也不改写 v2.0 结论。

- **调度职责在应用服务内闭环。** `src/qinghe/scheduler.py` 默认在应用进程启动一个轻量轮询线程，只读写应用库的 `scheme_schedules`/`schedule_runs` 与既有预报/快照/审计表；它不直接调用模型，只创建 `queued` 业务预报，由既有预报执行器异步调用模型服务。调度认领槽位使用 SQLite 单写事务；前序成功才复用末态滚动下一段，失败/耗尽进入显式终态。没有增加外部消息队列、分布式锁、独立调度服务或第二写者，原单机 SQLite 架构边界不变。
- **初态校正由领域命令维护不可变历史。** `src/qinghe/adjustments.py` 在应用库事务内为 queued 预报构建新输入快照、更新任务快照引用并追加前后值版本与审计，不覆盖旧快照；运行中/终态任务不可改。模型服务作业协议和其数据库所有权未被绕过，排队任务被认领后仍按既有 worker 协议执行。
- **验证边界。** 新增内容初版完成本地进程内自动化、契约、静态与脚本语法验证，原增量提交 `ee757b9` 随后推送并通过 GitHub Actions [run 52124737887](https://github.com/AsPang06/qinghe-forecast/actions/runs/52124737887) 的 `verify` 与 `container-build-and-http`；后者覆盖既有真实 HTTP 黄金路径，未新增对调度/校正 UI 的无头 Edge 点击。详见[测试报告第 9 节](测试报告.md)。生产 TLS/反向代理、多节点高可用、灾备、自动定时备份、容量/长稳/安全与外部 webhook 仍未验收；固定 Asia/Shanghai 的单机轮询线程不是生产调度平台。

## v2.2 课件对齐补强注记：必做基线、受控删除与当前架构边界

> 本节只记录对照课程第四讲后的当前增量与验证现状，不重写上方冻结架构或其历史注记。当前总报告见 [`总结报告 v2.2`](../report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)，详细证据见[测试报告第 10 节](测试报告.md)。

- **必做映射。** M1 资料入库与质控、M2 预报流水线、M3 结果管理、M4 方案管理、M5 留痕均已由现有平台纵切承担；O4 基础工作台已作为选做交付，O1 实时校正、O2 超警自动判别并通知、O3 集合预报未实现。v2.2 补的是 M4 缺失的受控删除入口，不扩充生产范围或把既有选做改装成必做。
- **删除职责仍在应用服务与方案聚合中。** `DELETE /api/v1/schemes/{scheme_id}` 经 API 适配层鉴权进入 `governance.delete_scheme`，由应用层在同一 SQLite `BEGIN IMMEDIATE` 事务校验管理员/原因/幂等、活动与引用条件，写 `scheme_deletions` 墓碑和追加式 `SCHEME_DELETED` 审计；SQLite 触发器阻止墓碑/修订被更新或删除，普通读查询过滤墓碑。不新增微服务、队列、存储或对模型服务的调用，分层与依赖方向不变；`scheme_deletions` 与 `scheme_revisions`、原方案及审计共同保留可追溯历史，物理行不擦除。
- **契约与前端。** OpenAPI 新增管理员 `deleteScheme`、请求原因、幂等/错误语义并纳入轻量 RBAC 校验，当前为 32 operations / 12 app_writes / 71 schemas / 264 refs；工作台方案列表为符合条件的管理员提供删除入口，仅静态语法检查，没有新增真实浏览器点击验收。模型服务协议、端口、SQLite 单机单写者与后台 worker 边界未改变。
- **当前验证事实。** v2.2 工作树本机复跑 82 passed、43 subtests passed，综合覆盖率 84%，Ruff、契约、四场冻结回归、文档与报告静态核验通过；具体范围见[测试报告第 10 节](测试报告.md)。本轮未重跑真实双进程 HTTP、无头 Edge、Docker Compose、备份恢复或远端 CI；归档通过仅属既有基线，不能外推为新增删除/调度/校正交互的 E2E 或生产结论。自动调度仍为单机 worker，线上 TLS/反向代理、容量/长稳、高可用、灾备、安全与真实第三方通知仍待验收。

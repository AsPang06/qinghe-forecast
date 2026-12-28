# 青河流域洪水预报系统（二期）

青河流域洪水预报系统把新安江水文模型封装为可审计的预报业务应用：导入资料并质控，管理方案与参数，执行异步预报和自动调度，复核、签发并更正产品，保留完整审计链。本仓库是二期最终交付仓库，包含数值内核、模型服务、应用服务、浏览器工作台、契约、部署定义和工程文档。

**当前交付口径：** 代码与 [OpenAPI 契约](openapi.yaml)为 `0.2.0`；[总结报告 v2.2](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf)是唯一随仓库分发的报告版本。

## 1. 已交付能力

| 能力 | 说明 |
|------|------|
| 数值内核与模型服务 | `src/xaj/` 实现三水源新安江模型；独立 `model-service` 通过受控 HTTP 接口调用，应用与模型数据分库存放。 |
| 资料与质量 | 场景、站点、事件及数据批次入库；缺测、负值、范围、时间退避、间隔异常等质控告警可查询与确认，原始观测不改写。 |
| 方案与参数 | 模型版本、冻结参数集与方案治理；支持手工、每日和汛期自动调度；仅管理员可受控删除未使用的非活动方案，保留墓碑与历史。 |
| 预报流水线 | 预报员提交预报或回放，系统冻结输入快照和方案版本，后台执行器异步调用模型；超时或异常按有界退避重试，失败留痕。 |
| 调度与初态校正 | 调度 worker 到点只创建排队任务，遵循前序成功约束与终态通知；值班长可对尚未被模型认领的任务提交带原因、幂等键和审计的新不可变初态快照。 |
| 产品治理 | 仅值班长可退回草稿、首次签发或基于新草稿更正已签发产品；已签发产品不可变，更正链可追溯，回放另建任务。 |
| 工作台与运维 | 原生 HTML/JS 工作台覆盖登录、预报、方案、质控、产品、监控、审计与受控删除；提供健康检查、结构化 JSONL 日志、通知落盘/可配 webhook 和单机备份恢复演练脚本。 |

权限边界：`forecaster` 可查询资料、发起预报与回放；`chief` 负责退回、签发、更正及排队期初态校正；`admin` 查看参数集、管理方案配置与受控删除、查看质控告警、监控和审计；`inspector` 查看质控告警、监控与业务数据并确认告警。全部角色受 RBAC 约束，任何角色都不能绕过业务服务直接改库。模型服务只接受版本引用、输入数组和初态，不接受原始参数、用户身份或数据库连接。

## 2. 快速运行

已验证环境为 Windows 11、Python 3.14.8。运行依赖见 [requirements.txt](requirements.txt)，测试与报告工具依赖见 [requirements-dev.txt](requirements-dev.txt)。

```powershell
python -m pip install -r requirements.txt
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src'
$env:QINGHE_INTERNAL_TOKEN = '<随机内部令牌>'
$env:QINGHE_MODEL_URL = 'http://127.0.0.1:8001'
$env:QINGHE_BOOTSTRAP_PASSWORD = '<至少 8 个字符的本地引导口令>'

# 终端 A：独立的模型服务，默认监听 127.0.0.1:8001
python -X utf8 -m qinghe.model_service

# 终端 B：应用与工作台，默认监听 127.0.0.1:8000
python -X utf8 -m qinghe.api
```

两个进程必须使用相同的 `QINGHE_INTERNAL_TOKEN`；未配置令牌时模型服务拒绝启动，应用的健康检查会把模型依赖报告为不可用。设置引导口令后首次启动会创建 `forecaster`、`chief`、`admin`、`inspector` 四个本地演示账号（口令相同，仅用于本地演示，请勿用于生产）。启动后访问 `http://127.0.0.1:8000/ui/`，`GET /health` 返回数据库、参数注册表、模型服务和通知投递的检查结果。SQLite 默认位于 `var/`，JSONL 运行日志默认位于应用数据库旁的 `logs/`。

也可使用 [compose.yaml](compose.yaml) 启动容器化的 `model-service` 与 `backend`，两服务均带健康检查、只读根文件系统与非 root 运行约束。容器内数据库保存在命名卷，销毁卷会清空演示数据。

## 3. 验证与复现

最终工作树的本地质量门禁实测如下（[报告构建日志](report/build/v22-pytest.log)与 [report/build/](report/build/) 下的 `v22-*` 文件为原始记录）：

| 检查 | 结果 |
|------|------|
| 冻结回归 `tests/regression.py` | 4 / 4 PASS；最大 DC 降幅约 `1.478e-5`，门禁为单场不超过 0.01 |
| `pytest tests -q -p no:cacheprovider` | 82 passed，43 subtests passed，无失败或跳过 |
| 分支覆盖率 `coverage report --fail-under=80` | 84%（3267 statements / 435 missed / 856 branches / 173 partial） |
| `ruff check .` | PASS |
| `tools/validate_contract.py` | PASS；32 operations / 12 app_writes / 71 schemas / 264 refs |
| `tools/check_report_v22.py` | 36 页；目录 47/47、关键文本锚点 56、可抽取文本页 36/36 |

交付后补充复验阶段对当前工作树再次完成本地补充复验，上述测试、覆盖率、四场回归和静态检查结果一致，且实际通过了本机双进程 HTTP、无头 Edge 既有基础流程 42/42、备份恢复/重启演练，以及当前工作树镜像的容器 HTTP 验收（含受控删除、自动调度与排队初态校正）。本阶段记录见 [`_evidence/post-delivery-revalidation/`](_evidence/post-delivery-revalidation/README.md)；它不覆盖 `report/build/v22-*` 的既有签核归档，也不等于远端托管 CI 已重跑。

```powershell
python -m pip install -r requirements-dev.txt
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'src'
python -X utf8 tests/regression.py
python -X utf8 -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage run --branch --source=src -m pytest tests -q -p no:cacheprovider
python -X utf8 -m coverage report -m --fail-under=80
python -X utf8 -m ruff check .
python -X utf8 tools/validate_contract.py
python -X utf8 tools/check_docs.py
python -X utf8 tools/check_report_v22.py
```

四场冻结黄金事件的 DC 与 RMSE 见第 4 节回归表。该门禁证明对冻结资料的数值行为保持，不代表对新流域或真实洪水的精度保证。

| 场次 | DC | 冻结参考 DC | RMSE | 判定 |
|------|----|-------------|-------|------|
| event1 | 0.99973309 | 0.99973805 | 1.227 | PASS |
| event2 | 0.99838818 | 0.99838771 | 9.158 | PASS |
| event3 | 0.99971539 | 0.99973017 | 3.094 | PASS |
| event4（校验） | 0.99906088 | 0.99905639 | 3.488 | PASS |

真实 HTTP 黄金路径和多级权限的端到端验收由 [scripts/smoke_day28.py](scripts/smoke_day28.py) 执行；浏览器验收脚本为 [scripts/ui_smoke_day28.mjs](scripts/ui_smoke_day28.mjs)，依赖本机固定路径的无头 Microsoft Edge，复跑前应将 `QINGHE_EVIDENCE_DIR`、`QINGHE_UI_WORK_DIR` 指向独立输出目录，避免覆盖原始记录。CI 定义在 [.github/workflows/ci.yml](.github/workflows/ci.yml)，包含质量门禁、隔离备份恢复演练、真实 HTTP 黄金路径以及容器构建与回环 HTTP 验收。

## 4. 文档与交付物

| 文档 | 内容 |
|------|------|
| [总结报告 v2.2（PDF）](report/青河流域洪水预报系统（二期）总结报告_v2.2.pdf) / [DOCX](report/青河流域洪水预报系统（二期）总结报告_v2.2.docx) | 背景、需求、总体设计、模型与实现、测试与验收、总结与展望；按课程要求逐项说明必做 M1–M5 与选做 O1–O4 的完成情况。 |
| [软件需求规格说明](docs/SRS.md) | 功能需求、非功能需求、接口与数据要求、验收标准和需求追踪；仅描述最终交付范围。 |
| [架构设计](docs/architecture.md) | 五层逻辑架构、两进程部署、数据与信任边界、关键机制及技术选型。 |
| [领域模型](docs/domain-model.md) | 实体、状态机与核心业务不变量，覆盖调度、初态校正和受控删除。 |
| [测试报告](docs/测试报告.md) | 最终验收环境、测试范围与策略、自动化与端到端实测结果、需求覆盖和残余边界。 |
| [运行手册](docs/RUNBOOK.md) | 本地及容器启动、配置项、角色操作、自动调度、初态校正、受控删除、日志重试与备份恢复。 |
| [架构决策记录](docs/adr/0001-modular-monolith-and-model-service.md) | 五篇 ADR，记录模块化单体与独立模型服务、SQLite 与审计、契约与信任边界、冻结参数与回放、可观测性与质量门禁。 |
| [贡献指南](CONTRIBUTING.md) | 提交规范、不可破坏的领域事实、提交前验证与文档写法。 |

工程图位于 [docs/diagrams/](docs/diagrams/)：五层架构、可审计业务流程与覆盖 23 张已落库业务表的领域实体关系图，均由 [tools/generate_diagrams.py](tools/generate_diagrams.py) 生成；当前报告 DOCX 可由 [tools/build_report_v22.py](tools/build_report_v22.py) 重建并以 LibreOffice 导出 PDF，交付 PDF 与页码核验由 [tools/check_report_v22.py](tools/check_report_v22.py) 校验。

`_evidence/` 主要保留实施各检查点的原始运行日志与截图，仅供追溯；除明确标注为当前工作树补充复验阶段的 [`post-delivery-revalidation`](_evidence/post-delivery-revalidation/README.md) 外，其中的阶段名称、旧读数和旧链接不代表当前版本状态。`docs/reviews/` 是早期设计阶段的评审记录，不是对本最终交付版本的审批。当前状态一律以本页、现行工程文档、`report/build/v22-*` 和交付后补充复验阶段记录为准。

## 5. 验证边界

- 自动化测试主体是进程内 TestClient、临时 SQLite 与单元测试；交付后补充复验阶段另行实际复跑了本机真实双进程 HTTP、静默备份恢复/重启、既有基础路径的无头 Edge 与当前镜像的容器 HTTP。这些实际运行与进程内测试仍不能互相替代。
- v0.2.0 的自动调度与排队初态校正、v2.2 的受控删除有后端自动化，并在交付后补充复验阶段的当前镜像容器 HTTP 验收中分别验证了真实调度触发与游标推进、排队任务两次初态校正、管理员受控删除及权限边界；其新增工作台控件仍未做真实浏览器点击、可访问性或完整 1366×768 验收。无头 Edge 的 42/42 复跑仍只覆盖较早的基础业务路径。
- 最近一次归档的托管 runner 结果属于提交后的 `v0.2.0` 检查点；交付后补充复验阶段在本地复跑了 CI 的主要门禁、HTTP、备份演练与基础 UI，并补充当前镜像的容器 HTTP 验收，但该阶段运行验证未触发远端托管 runner，不将本地复跑写成托管 CI 通过。
- 系统面向单机演示与课程验收：没有实时校正、超警自动判别并通知、集合预报等选做功能；也没有生产 TLS/反向代理、容量压测、多节点高可用、异地灾备、跨浏览器兼容、渗透测试或外部生产通知通道的验收结论。
- 自动调度为单机进程内 worker，备份恢复为手动脚本演练，均不等同于生产调度平台或自动定时备份。模型回归只针对冻结合成历史资料。

## 6. 仓库结构

```text
qinghe-forecast/
  README.md                 本页
  docs/                     需求、架构、领域模型、测试报告、运行手册、ADR 与设计图
  report/                   现行总结报告 v2.2（DOCX/PDF）与 report/build/ 构建核验记录
  src/xaj/                  新安江数值内核、数据验证与评价指标
  src/qinghe/               模型服务、应用 API、领域服务、存储、调度与可观测性
  web/index.html            原生浏览器工作台
  openapi.yaml              OpenAPI 3.1 契约（contract_version 0.2.0）
  configs/                  参数方案与质控配置
  data/golden/              冻结黄金资料与指纹
  tests/                    单元、集成、契约、水均衡与回归测试
  scripts/                  HTTP、无头 Edge 与备份恢复演练脚本
  tools/                    契约、文档、图表与报告生成/检查工具
  _evidence/                过程性原始运行记录（仅供追溯）
  Dockerfile, compose.yaml  容器部署定义
  .github/workflows/ci.yml  GitHub Actions 持续集成
```

## 7. 演示与安全说明

本仓库使用本地演示账号和默认回环端口，默认口令与内部令牌只适用于本机或隔离 CI，公开部署前必须替换为高强度随机值。不要提交 `.env`、真实凭据、本地数据库或用户数据；日志不记录口令和令牌。需要重置演示环境时，停止服务后删除本地 `var/` 数据库并重新设置引导口令即可重建。

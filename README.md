# 青河流域洪水预报系统（二期）

> **内部讨论稿 · v0.2 · 2026-12-26**
> 在青河流域虚拟教学场景中，把一期的新安江模型研究交付推进为可查询、可预报、可复核、可追溯的工程系统。

本仓库是**青河流域洪水预报系统（二期）**独立工作包。一期成果与黄金数据作为冻结输入保留；二期在不改变一期数值口径的前提下，分阶段建立需求与领域模型、软件实现、测试证据和总结报告。

## 当前可交付范围

| 工作线 | 12/26 可核验成果 | 边界 |
|---|---|---|
| 需求规格 | [第3章 需求规格说明](docs/SRS.md) | 目标需求，不等于均已实现 |
| 领域模型 | [领域模型初稿](docs/domain-model.md) 与 [ER 图](docs/er.png) | 逻辑模型，不等于已建全量表 |
| 数据与质控 | 四场黄金资料入库、带批次留痕的离线质控、结构化 P1 告警 | 不修补原始观测；不出报表或自动通知 |
| 模型服务 | 独立 FastAPI 服务，真实 xaj 内核，版本引用、异步作业、结果持久化 | 未接入消息队列或生产部署 |
| 应用基础 | 应用独立进程、SQLite、登录/角色、只读资料与作业查询 API、最小工作台 | 未完成方案审批、预报签发、更正与审计全流程 |
| 报告 | [总结报告（草稿）v0.2](report/青河流域洪水预报系统（二期）总结报告_草稿.pdf)（27 页）及 [DOCX](report/青河流域洪水预报系统（二期）总结报告_草稿.docx) | 第 3–4 章成稿；第 5–7 章为明确待补骨架 |
| 留痕 | [2026-12-26 证据索引](_evidence/2026-12-26/README.md) 与原始日志 | 实跑记录，不将跳过用例算作通过 |

一期 12/25 的契约/设计基线与黄金数据未改写；首夜记录见 [_evidence/2026-12-25/README.md](_evidence/2026-12-25/README.md)。本文档与报告均不表示系统已经整体验收或部署。

## 数值和合规边界

- 青河流域为虚拟教学流域（F=2000 km²、Δt=6 h）；观测与率定资料为冻结教学数据，不是真实防汛依据。
- `calib-2023A/1.0.0` 是冻结参数集，`xaj/1.0.0` 是一期内核版本；执行器只接受登记版本，不允许请求直接注入参数或自定义代码。
- 黄金四场全量回归与一期基线 DC 逐位一致；总门限为任一场 DC 相对下降不得超过 `0.01`。
- 数据入库与质控按规则报告异常，不擅自填补/更正原始值；被隔离批次不能作为正式预报输入。
- 应用 API 是实现中的一个只读/认证子集，模型服务是独立进程；目标契约（含尚未实现部分）以仓库 [OpenAPI](openapi.yaml) 为基础，完整接口范围不在本阶段宣称已完成。

## 本次使用的环境

Windows；Python **3.14.8**（`python`，实际解释器可用 `sys.executable` 查看）；时区按 `Asia/Shanghai`；控制台建议 `$env:PYTHONUTF8='1'` 并给 Python 加 `-X utf8`。打包约束见 [requirements.txt](requirements.txt)，开发/测试约束见 [requirements-dev.txt](requirements-dev.txt)；库房版本的精确读数在 [证据索引](_evidence/2026-12-26/README.md)。

## 快速开始

在仓库根目录打开 PowerShell：

```powershell
$env:PYTHONUTF8='1'
python -X utf8 -m pip install -r requirements-dev.txt
$env:PYTHONPATH="$PWD\src"
python -X utf8 -m qinghe.bootstrap
```

引导会创建 `var/qinghe-app.sqlite3` 与 `var/model-jobs/`，登记冻结参数/模型版本，幂等导入四场黄金数据并创建四个示例角色。`var/` 是运行时目录，不提交。若要启用真实登录，还需给应用和引导设置同一个非默认初始口令（至少 8 个字符；不复用仓库内的示例凭据）：

```powershell
$env:QINGHE_BOOTSTRAP_PASSWORD='<自行设置至少8位的引导口令>'
$env:QINGHE_INTERNAL_TOKEN='<自行设置的内部服务令牌>'
python -X utf8 -m qinghe.bootstrap
```

引导口令只用于首次创建不存在的示例账号；已有账号不会被重置。默认值仅用于本地演示，不得用于公开环境。

### 两个进程：只读工作台 + 独立模型服务

终端 A（应用端口示例 8000；不是本机已经常驻的服务）：

```powershell
$env:PYTHONPATH="$PWD\src"
python -X utf8 -m uvicorn qinghe.api:create_app --factory --host 127.0.0.1 --port 8000 --app-dir src
```

终端 B（模型服务端口示例 8010，必须设置与调用方相同的内部令牌）：

```powershell
$env:PYTHONPATH="$PWD\src"
$env:QINGHE_MODEL_SERVICE_PORT='8010'
python -X utf8 -m uvicorn qinghe.model_service:create_app --factory --host 127.0.0.1 --port 8010 --app-dir src
```

浏览器访问 `http://127.0.0.1:8000/`，以引导账号登录，可查看四场资料状态、40 时段序列和质控告警，并从工作台提交一次使用冻结版本与全零冷启动初态的模型演示。该演示只证明链路可工作；其误差不是精度验收。应用端口、模型服务地址与令牌须与环境变量一致；示例账号和口令可在本地引导说明中查到，但不要提交自设口令或令牌。

### 一条命令的可复现 HTTP 冒烟（推荐验收）

```powershell
python -X utf8 scripts/smoke_http.py --result-json _evidence/2026-12-26/model-event1-result.json
```

脚本自动分配空闲端口、在临时目录创建数据库、生成随机一次性的模型令牌，启动并清理**应用和模型服务两个独立子进程**，随后真实 HTTP 登录、读取四场并与黄金源值比对、检查 5 条质控告警、验证模型服务无令牌 401/有令牌 200，提交 event1 冷启动作业、轮询 `succeeded` 并读回 40 点结果与末态。它不覆盖 `var/` 或证据文件之外的路径；`--result-json` 仅写调用方显式指定的结果快照。运行前后端代码均在同一 `src/` 中，但作为两个进程分别监听。

## 复现测试与数值回归

```powershell
# 后端、黄金数据、内核、校验器等真实 unittest
python -X utf8 -m unittest discover -s tests -v

# 定向后端验收（17 项）
python -X utf8 -m unittest tests.test_backend -v

# 一期冻结回归；不会拟合或改变参数
python -X utf8 tests/regression.py
```

12/26 记录的完整套件结果为 **36 项：31 通过、5 个原一期 pandas 用例因当前系统 Python 未装 pandas 显式跳过**。5 个跳过不是通过，也未关闭；如环境安装 pandas 可重新运行。`scripts/smoke_http.py` 不依赖 pytest；`unittest` 是仓库验证入口。

## 目录导引

| 路径 | 职责 |
|---|---|
| `src/xaj/`、`configs/params/`、`data/golden/` | 一期内核、冻结参数、四场黄金资料；不被二期改写 |
| `src/qinghe/golden.py` | 黄金资料只读加载、观测序列与值比对 |
| `src/qinghe/storage.py` | 应用/模型库表、黄金幂等入库、批次隔离、质控规则评估与告警 |
| `src/qinghe/security.py` | 口令散列、会话、角色权限、服务令牌、引导初始化 |
| `src/qinghe/settings.py` | 应用、模型作业库、监听地址与端口等环境配置 |
| `src/qinghe/errors.py` | 统一错误信封与领域错误 |
| `src/qinghe/model_service.py` | 独立模型 HTTP 服务：令牌、版本解析、真实内核适配、异步作业、结果 |
| `src/qinghe/api.py` | 应用认证/会话/只读 API 适配层，不把模型作业写成同步计算 |
| `web/index.html` | 原生 HTML/CSS/JS 最小工作台，调用应用 API |
| `scripts/smoke_http.py` | 自起双进程的完整演示/验收脚本 |
| `scripts/validate_contract.py` 与 `tests/` | 原一期/首夜契约回归、后端验收、黄金与数值门禁 |
| `configs/qc/rules.yaml` | 可审计的质控规则与严重度配置 |
| `tools/build_report.py`、`tools/check_report.py` | 报告 DOCX 构建与渲染 PDF 的页图/内容检查 |
| `report/build/v02-pages.json` | v0.2 静态目录的 PDF 核对页图 |
| `_evidence/2026-12-25/`、`_evidence/2026-12-26/` | 两夜交付的取证；不代表后续阶段工作 |

## 数据、质控和模型服务的实现语义

- **原始值可追溯。** 导入保存来源名、SHA-256、批次状态、行数和原始观测；同一黄金源重复导入会命中既有批次，不生造新观测。原始资料被隔离时，告警和批次关系仍保留。
- **质控是离线门禁。** 已覆盖必填空值、`-999` 缺测、负雨量/蒸发/流量、时间回退、观测间隔违规；告警带规则、位置、严重度和时间。事件 1 冻结资料有 5 条结构化 P1 告警，不修改原始值；模块不发送短信或自动通知。
- **版本解析在服务端。** 模型作业只接受参数集 `name/version` 与模型版本 `name/version`，服务读取冻结 YAML 并调用真实 xaj 引擎。请求无效或版本非法在入队前拒绝；失败作业与成功结果均持久化，错误不含令牌。
- **最小工作台只做已接入的只读与演示流程。** 未实现的业务（方案激活/回滚、签发/更正、审计检索、告警确认等）不伪装成可用按钮或成功结果。

## 报告成稿与复核

```powershell
python -X utf8 tools/build_report.py --out report/青河流域洪水预报系统（二期）总结报告_草稿.docx --pages report/build/v02-pages.json
python -X utf8 tools/check_report.py --pdf report/青河流域洪水预报系统（二期）总结报告_草稿.pdf --expect report/build/v02-pages.json
```

报告以 `docx` 为可编辑源，PDF 为交付渲染件；DOCX 需在目标环境渲染/更新分页，PDF 目录使用核验过的静态页码。第 1–2 章为一期事实，第 3 章依据 [docs/SRS.md](docs/SRS.md)，第 4 章依据 [docs/domain-model.md](docs/domain-model.md)；第 5–7 章仍是骨架并在标题标明待补。`check_report.py` 需 `pypdf`；环境未装时可使用已记录的报告核查日志，不能把未复查写成通过。

## 留痕、基线与后续

- 每夜证据独立保存；[12/25 索引](_evidence/2026-12-25/README.md) 记录一期交付，[12/26 索引](_evidence/2026-12-26/README.md) 给出 12/26 的实跑结果、解释边界和原始日志入口。测试结果、数值回归和报告检查均以这些可复现命令与留存日志为准。
- 所有二期目标需求与领域约束的权威来源仍是 `docs/SRS.md`、`docs/domain-model.md` 和已冻结的接口契约；本报告没有将目标条款升格为验收事实。
- 未完成：完整业务闭环（方案管理、签发更正、审计检索、通知调度）、生产部署、并发与容量测试、真实设备接入、以及对未知洪水的精度保证。后续迭代应补上这些能力并新增独立证据，不追溯修改本阶段日志。

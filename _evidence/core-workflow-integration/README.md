# 核心业务贯通阶段证据索引

本目录是核心业务贯通阶段工作包的实际运行留证。所有文件来自本机仓库当前代码的一次或多次真实执行，不来自设计图、历史阶段日志或手工填写的结果。原始 JSON 的 `date`、`started_at`、`finished_at` 等机器字段由脚本写入并原样留存，本文不展开具体运行时刻。

## 1. 结论速览

| 证据 | 命令 / 产生方式 | 本次实际结果 |
|---|---|---|
| 全量自动化测试 `unittest-full.log` | `python -X utf8 -m unittest discover -s tests -v` | `Ran 45 tests in 17.459s`，`OK (skipped=5)`；5 项为系统 Python 缺 pandas 的历史 QC 用例显式 skip，其余 40 项通过。含本轮新增 `tests/test_day27.py` 9 项（方案/预报/审计集成）与沿用 `test_backend.py` 18 项 |
| 契约校验 `contract-validation.log` | `python -X utf8 tools/validate_contract.py` | exit 0；`operations=29 app_writes=10 schemas=61 refs=226`；轻量结构、RBAC 与信任边界通过。注意这是完整**目标契约**的静态校验，不等于 29 项都已实现 |
| 黄金回归 `regression.log` / `regression.json` | `python -X utf8 tests/regression.py --json _evidence/core-workflow-integration/regression.json` | event1–4 全 PASS，DC 下降均为 `+0.000e+00`；引擎与一期冻结资料未改 |
| 真实 HTTP 冒烟 `http-e2e.json` / `.log` | `python -X utf8 scripts/smoke_day27.py --result-json _evidence/core-workflow-integration/http-e2e.json` | `pass=true`：真实回环端口启动独立 App 与模型服务；四角色登录、管理员五类方案动作、预报员越权 403、起报 202→succeeded、40 点+7 指标、CSV 40 行、回放新预报、审计全链校验均通过；耗时 4.079 s |
| 真实浏览器验收 `ui-e2e.json` / `.log` | `node scripts/ui_smoke_day27.mjs`（Windows Edge headless + CDP） | `pass=true`；30 项断言通过，`consoleErrors=[]`、`runtimeExceptions=[]`、`badResponses=[]`、`failedRequests=[]`、`dialogs=[]`；产出 4 张截图与下载的 CSV |
| 报告回填核验 `report-check.log` | `python -X utf8 tools/check_report.py --write report/build/v03-pages-verified.json`（在最终 PDF 生成之后） | exit 0；`anchors=40`，`pages with extracted text=34/34`；单页目录 32 项页码与打印页脚一致；第 6–7 章仍是待补骨架 |

## 2. 真实 HTTP 结果摘录（以 JSON 原值为准）

- 服务健康：App `/health` 的 `database`、`param_registry`、`model_service` 子检查均为 `ok`，`contract_version=0.1.0`；模型服务 `/health` 不带内部令牌 401、带令牌 200。
- 业务路径：预报员创建方案得 403 `ROLE_NOT_ALLOWED`；管理员登记方案（draft）、激活、再登记、切换（旧活动方案自动 inactive）、回滚（停用当前方案并恢复历史方案为 active）；每次迁移产生 scheme_revision 与审计事件。方案创建/迁移通过 `Idempotency-Key` 与载荷哈希复用；同键异载荷 409 `IDEMPOTENCY_KEY_REUSED` 的行为由集成测试覆盖。
- 起报：提交后 HTTP 202、`task_status=queued`；后台 worker 原子领取并调模型服务，最终 `succeeded`，`attempt_count=1`、`duration_ms=147.576`、过程点 40 个、`snow=0`。冻结输入为 event1，`input_snapshots.payload_sha256` 以 `9518e5ad…` 开头；冻结方案修订、模型 `xaj/1.0.0`、参数集 `calib-2023A/1.0.0` 与 YAML SHA-256。
- 历史复现指标（本轮实际运行值，不是新率定或新精度结论）：`dc=0.999738048391094`、`rmse=1.2152964480140294`、`kge=0.99575897496906`、`peak_obs_m3s=274.1`、`peak_sim_m3s=270.2489`、`peak_err_pct≈−1.40%`、`peak_time_err_h=0.0`、`runoff_depth_obs_mm≈20.44`、`runoff_depth_sim_mm≈20.35`、`runoff_depth_err_pct≈−0.42%`。这是四场历史资料中的 event1 复现，不外推为任意洪水保证。
- 回放：新 forecast 的 `replay_of_forecast_id` 指向源预报，输入快照与方案修订相同，仍走同一队列/worker/模型服务，产生新 ID 与新审计 `FORECAST_REPLAYED`，不覆盖源记录。
- 审计：真实 HTTP 路径共产生 9 条审计（方案动作 + 预报请求/成功/回放等），`governance.verify_audit_chain` 对全链重算 `ok=true`，`entries=9`，链头以 `c625593a…` 开头。由集成测试额外验证篡改可检测、追加式触发器和事务回滚。哈希链是发现外改与串起责任链，不是外部公证或绝对不可改写。

## 3. 真实 UI 结果摘录

- 用 Edge headless 经 CDP 操作与用户相同的 `/ui/` 页面和真实后端；不是直接调用内部 Python 函数。
- 30 项检查覆盖：登录与角色提示；方案列表、登记、激活/切换、停用、回滚、选中状态；预报员角色下起报按钮与方案管理不可用边界；起报后状态从排队/执行中轮询到成功；详情区 7 项指标、末状态、40 行逐时点表、原生 SVG 中 557 个折线点与 6 根倒挂雨量柱；CSV 下载与实际内容；刷新后记录仍可查；快照回放产生第二条 succeeded 记录且新详情显示“回放来源预报”、不再开放二次回放；全程无控制台错误、未捕获异常、失败请求。
- 截图：`ui-schemes.png`（管理员方案治理）、`ui-forecast-detail.png`（详情整页/滚动视图）、`ui-forecast-detail-top.png`（指标与过程线）、`ui-forecast-replay.png`（回放后详情）；`ui-forecast-export.csv` 是浏览器实际下载的 7570 字节、40 数据行 CSV，带 BOM，与详情 40 个逐时点一致。
- 证据是单机一次真实运行，不是跨浏览器兼容性矩阵或并发容量测试。脚本中 Edge 路径为 Windows 常规安装路径，跨环境需按脚本顶部 `EDGE` 调整；可用 `QINGHE_TEST_PYTHON` 指定测试用 Python。

## 4. 文件清单与查看顺序

| 文件 | 内容 |
|---|---|
| `unittest-full.log` | 全量 unittest 的逐项名称与结果、5 项 skip 原因、最终 45 tests OK |
| `contract-validation.log` | 目标契约计数与按操作的 RBAC 映射、结构/边界校验结论 |
| `regression.log` / `regression.json` | 四场一期间冻结基线的 DC/RMSE/下降/门禁结果，JSON 为机器可读原件 |
| `http-e2e.log` | 真实 HTTP 冒烟的人读步骤日志（阶段性状态、方案/预报/审计结果与最终 PASS） |
| `http-e2e.json` | 同一 HTTP 运行的完整机器可读结果：health、model_service、schemes、forecast、points、metrics、export、replay、audit 等 |
| `ui-e2e.log` | 真实浏览器流程的逐步输出与 30 个勾选断言 |
| `ui-e2e.json` | 浏览器运行的 checks 明细、控制台/网络异常、截图元数据、CSV 与详情对照数据 |
| `ui-*.png`、`ui-forecast-export.csv` | 浏览器实际渲染与下载的实件 |
| `report-check.log` | 报告 40 个锚点、34 页文本、目录 32 项与页码回填核验输出 |

## 5. 复现方式与限制

```powershell
cd D:\新安江模型\qinghe-forecast
$env:PYTHONUTF8='1'
python -X utf8 -m unittest discover -s tests -v
python -X utf8 tools\validate_contract.py
python -X utf8 tests\regression.py --json _evidence\core-workflow-integration\regression.json
python -X utf8 scripts\smoke_day27.py --result-json _evidence\core-workflow-integration\http-e2e.json
node scripts\ui_smoke_day27.mjs
python -X utf8 tools\check_report.py --write report\build\v03-pages-verified.json
```

- HTTP/UI 冒烟脚本自行选空闲回环端口并启动两个独立 uvicorn 进程；一次性数据库与运行态放在被 gitignore 的 `_probe/`，不会改写 `var/` 运行库或冻结参数/黄金数据。脚本结束时清理自己启动的进程。
- 这些证据证明的是核心业务贯通阶段范围内的实现：方案登记/激活/停用/回滚、冻结快照的异步起报、结果查询/导出/回放、幂等/事务/审计与最小工作台。它不证明退回/签发/更正/正式产品、告警确认与调度、D3–D5、容器编排、远端 CI、备份恢复、容量/高可用或全部 M1–M5 验收已完成。
- 实际运行值随数据库初始 ID 等可能变化；比较时看字段含义、断言与门禁，不改冻结基线去迁就结果。

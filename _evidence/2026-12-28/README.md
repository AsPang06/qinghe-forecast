# 2026-12-28 证据索引 · 预报签发与更正、质控告警、监控审计、部署配置

这些文件随 12/28 工作包一起交付，原始记录未手工修改。`date=2026-12-28` 是工作包标识；`started_at`、`finished_at` 与日志中的时间来自实际运行的机器时钟，均为 **2026-12-26 UTC 12:0x**（Asia/Shanghai 12/26 晚）。没有为对齐目录名改写原始时间戳。

## 先看结论与验证边界

- **实际运行过：** 本机 Python 3.14.8、两个独立 uvicorn 进程、真实回环 HTTP、真实无头 Edge（Chrome DevTools Protocol）；全量 unittest 59/59、契约校验 PASS、四场冻结回归 PASS、HTTP 黄金路径 PASS（7.267 s）、浏览器路径 PASS（42/42 项、9 张截图）。
- **容器运行：** 本机 Windows 11 + Docker Desktop 4.103.0（WSL2 后端，Engine 29.10.2、Compose v5.8.1）实际构建镜像并启动 Compose 的 backend 与 model-service，两服务 `healthy`，Compose 服务真实 HTTP 黄金路径 `pass=true`；容器验收还补齐了 `requirements.lock` 中 FastAPI 运行期硬依赖 `opentelemetry-api==1.45.2` 的锁定。证据见根 [`README.md`](../../README.md) 第 2.1 节和 [`_evidence/2026-12-26`](../2026-12-26/README.md) 第 5 节。容器路线未重新驱动无头 Edge，本目录的浏览器证据属于原生双 uvicorn 路线。
- **范围：** 原生双进程 + 无头 Edge 是真实集成验收，不是生产容量、压力、安全渗透、跨浏览器、外部 webhook 或高可用验收。总报告 DOCX/PDF 未在本工作包刷新，仍为 v0.3。
- **原始记录：** 文本 UTF-8（仅 unittest 最终日志由 cmd 直接重定向；其他日志由早期 PowerShell 捕获的 UTF-16 转为 UTF-8，只规范编码，不改内容、时间或结果）。根 README 的表格对数值做了显示舍入，明细以本目录 JSON、CSV 或日志原文为准。

## 文件清单

| 文件 | 证据内容 | 结果摘要 |
|---|---|---|
| [`environment.txt`](environment.txt) | 本机可执行环境探测 | Windows 11、Python 3.14.8、Node/Edge、Docker Desktop 4.103.0/WSL2；`docker、wsl` 可用，`compose_runtime_check=PASS`（两服务 healthy） |
| [`unittest-full.log`](unittest-full.log) | `python -X utf8 -m unittest discover -s tests -v` | **Ran 59 tests in 30.210s / OK**；无 skip、无 failure/error。日志在 Dockerfile digest 测试正则更新后重新生成，是最终版本 |
| [`contract-validation.log`](contract-validation.log) | `python -X utf8 tools/validate_contract.py` | PASS；App OpenAPI QH-API-001 v0.1.0，29 个目标操作、10 个 App 写操作、61 schemas、226 refs；是轻量结构/RBAC/信任边界校验，非渗透测试 |
| [`regression.log`](regression.log) / [`regression.json`](regression.json) | `python -X utf8 tests/regression.py --json ...` | 四场冻结输入/基线/门禁 PASS；每场 DC 下降 `+0.000e+00`；无参数或黄金数据漂移 |
| [`http-e2e.log`](http-e2e.log) / [`http-e2e.json`](http-e2e.json) | `python -X utf8 scripts/smoke_day28.py --result-json ...` | 真实双进程 HTTP，`pass=true`，7.267 s，10 类预期审计动作均查得，通知本地日志 7 delivered / 0 pending / 0 failed；明细见下 |
| [`ui-e2e.log`](ui-e2e.log) / [`ui-e2e.json`](ui-e2e.json) | `node scripts/ui_smoke_day28.mjs` | 真实无头 Edge，`pass=true`，42/42 checks，9 张截图，约 20.4 s；运行时异常、console error、失败资源请求、预期外 4xx/5xx 均为空；明细见下 |
| [`ui-schemes.png`](ui-schemes.png) | 管理员方案治理界面 | 冻结参数集、草稿/激活/停用/修订与治理入口 |
| [`ui-forecast-detail.png`](ui-forecast-detail.png) | 被退回的成功预报详情 | `returned`；无签发按钮、无产品，提示重新起报；结果仍可读 |
| [`ui-forecast-detail-top.png`](ui-forecast-detail-top.png) | 详情页顶部/过程线 | 40 个过程点、指标、雨量柱及实测/模拟曲线 |
| [`ui-alerts-acknowledged.png`](ui-alerts-acknowledged.png) | 告警列表确认后 | 管理员/巡检证据；缺测告警显示操作者、时间、说明与已留痕，原始观测不改写 |
| [`ui-product-issued.png`](ui-product-issued.png) | 值班长签发首版产品 | 只读产品、不可变 SHA-256、意见、签发角色与时间 |
| [`ui-replay-draft.png`](ui-replay-draft.png) | 对已签发源预报回放后的新草案 | 新任务来源明确、状态 draft；不会自动成为正式产品或更正 |
| [`ui-product-corrected.png`](ui-product-corrected.png) | 更正签发后的产品 | 新不可变产品指向首版，首版未变；更正必须再次人工签发 |
| [`ui-monitoring.png`](ui-monitoring.png) | 管理员日常监控与通知健康 | 当日预报成功率、平均耗时、缺测、到达率空值、7 日滚动 DC、通知送达/待投递/失败 |
| [`ui-audit.png`](ui-audit.png) | 管理员审计和筛选 | 方案、起报、退回、告警确认、签发、更正全链与前后状态、理由、操作者、哈希链 |

## HTTP 实测明细（`http-e2e.json`）

命令在仓库根执行，脚本自选空闲回环端口并在 `_probe/` 创建一次性运行库，不写正式 `var/`、不改冻结资产。

- `pass=true`，`started_at=2026-12-26T12:01:45.831208+00:00`，`elapsed_seconds=7.267`，声明 `rbac_403_exercised`。
- 方案：冻结参数集 `calib-2023A rev2 → initial-v0 rev2 → calib-2023A rev4`；回滚产生新修订，未改写旧修订。方案记录见 `scheme_switch`，与历史 `sch_005b3e24fa75` 区分。
- 产品：首版 `prd_5735d3b7e7484c22`，SHA-256 `c242242d399d6f9b0feaa16a6036f5a2ab15e682f7eaa2a2b12e12490bb7674c`，预报 `fc_68b328f08ccc452b`，签发者 `usr_chief_01`。
- 回放：源 `fc_68b328f08ccc452b` → 新任务 `fc_c75692b2570448a3`；`points_identical=true`（40 点逐项）、`metrics_identical=true`；新任务签发为更正 `prd_cdd34d54cfb14bc0`。回放不自动签发。
- 告警：`QA-20261226-B8E9D6322BE0`，`missing_value` P1；初始开放告警 5，由 `usr_inspector_01` 确认一条，不是批量/自动确认全部。
- 权限实测（`rbac_403_exercised`）：forecaster 签发、admin 确认告警、forecaster 读监控、inspector 读审计，均为 403；响应日志/脚本文本可复核。
- 监控 `date=2026-12-26`、`timezone=Asia/Shanghai`：总任务3、成功3、成功率1.0、平均118.228333 ms、7日滚动 DC `0.999738048391094`、缺测0、`data_arrival_rate=null`（没有合格观察分母，不伪造 0/100%）。
- 通知健康：delivered=7（产品通知 `product_issued` 2 条：首版与更正版；告警通知 `qc_alert` 5 条），failed=0，pending=0，oldest_undelivered_at=null；本地真实 JSONL 共7行。webhook 未接真实第三方；失败/重试由自动化测试覆盖。
- 审计动作：`audit` 列出 10 类动作计数；HTTP 冒烟逐类经 `/api/v1/audit-logs?action=...` 查询并断言计数，另实测 inspector 读审计为 403。它不是密码学链重算报告；`verify_audit_chain` 的哈希链校验由 `test_day27` 自动化测试覆盖，UI 仅显示接口返回的哈希链字段。

## 浏览器实测明细（`ui-e2e.json`）

`node scripts/ui_smoke_day28.mjs` 启动一次性原生服务并驱动本机无头 Edge；不是预录、不是直接调 API 冒充 UI，也不是截图模拟 DOM。实际应用/模型回环端口记录在 `appUrl`、`modelUrl`；进程停止后地址失效，仅作证据。

- `pass=true`、`checks` 42 项全 true；`consoleErrors=[]`、`runtimeExceptions=[]`、`badResponses=[]`、`failedRequests=[]`、`badResponsesNotFavicon=[]`。
- UI 方案治理：管理员登记草稿并激活/切换/回滚；截图 `ui-schemes.png`；断言核对切换后 B 为 active/rev2、A 被置换为 inactive/rev3，以及回滚后 A 为 active/rev4、B 为 inactive/rev3。
- UI 起报与退回：forecaster 起报成功 `fc_db47d3ac9a554398`；chief 退回返回 `returned`，页面无产品视图且无签发/更正入口，提示重新起报；结果只读保留。产品查询 409 的接口边界由自动化测试核验，本 UI 脚本不伪造该 API 响应字段。
- UI 重新起报：`fc_ec87dace182f455c` 成功草稿；chief 签发 `prd_8a19634143434bcc`，SHA-256 `df1620f889e420e99d3c6d5bce1c09850334452b0b09c6363ce2597148833a76`。forecaster 对已签发源预报回放得 `fc_b3badd77daba4073`，仍是 draft；chief 对该新草稿签发更正 `prd_eaa2cccd0f444bfe`，SHA-256 `838d5df2b78cd260e768f46b157e226914d4696d64b3d4a4c883229771874381`，`supersedes=prd_8a19634143434bcc`。`ui-e2e.json` 保存 `originalAfter` 与更正 `product`，原产品的产品号、哈希、预报号、意见全部保持。
- UI 告警：管理员界面不显示起报按钮并提示仅预报员可起报；管理员不可确认告警的角色边界由 HTTP 403 和自动化测试核验。inspector 登录页面可确认，断言检查 `missing_value` 的 P1 目标行变为已确认、确认说明与 `usr_inspector_01` 留痕可见；open 按钮从 5 到 4，原始告警内容仍在。`ui-alerts-acknowledged.png` 对应实际状态。
- UI 管理员二登：监控成功率 100.0%（3/3）、平均约137 ms（仅成功且记录耗时的任务）、7 日滚动 DC 0.9997、缺测0、到达率显示 `—`；通知健康正常：送达7、待投递0、待重试失败0，断言同时核对页面与 `/health` 数值；`ui-monitoring.png`。
- UI 审计：共15条，含方案、起报、退回、告警确认、签发与更正；筛选更正动作后理由、操作者、实体迁移与哈希链可读；`ui-audit.png`。页面数据来自本次真实独立运行，和 HTTP 运行的预报/产品 ID 不同属正常。
- 截图完整路径/字节数在 `screenshots`，本目录同名 PNG 已全部落盘，可直接打开复核。日志 `ui-e2e.log` 列出 42 条检查逐项结果；`finished_at` 和 `started_at` 为真实时刻。

## 复现命令与边界

```powershell
$env:PYTHONUTF8 = '1'
python -X utf8 -m unittest discover -s tests -v
python -X utf8 tools\validate_contract.py
python -X utf8 tests\regression.py --json _evidence\2026-12-28\regression.json
python -X utf8 scripts\smoke_day28.py --result-json _evidence\2026-12-28\http-e2e.json
node scripts\ui_smoke_day28.mjs
```

这些命令已在本机实际通过；重跑会覆盖一次性回环日志/截图中的运行标识与时间，保留当前交付记录用于追溯。UI 脚本依赖本机 Edge 的固定路径（见脚本顶部），在没有 Edge 的机器上需调整；HTTP 脚本可独立运行，不需浏览器。容器路线由 `docker compose up -d --build` 构建启动，两服务健康且 Compose HTTP 黄金路径通过，证据见 [`_evidence/2026-12-26`](../2026-12-26/README.md)；容器路线未重新驱动无头 Edge。报告、SRS 等目标文档按各自版本记录，不把本目录的原生验收写成容器浏览器验收。

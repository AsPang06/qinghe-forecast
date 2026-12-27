# 2026-12-26 取证索引与复核记录

> 说明：第 1–4 节记录阶段 26 的模型服务取证与结论；第 5 节记录 F1 容器化的 Docker Compose 实际验收。各节原始日志与采集时间保留实际机器时钟。

青河流域洪水预报系统（二期）· 阶段 26 工作包。环境：Windows，Python 3.14.8，numpy 2.5.4，PyYAML 6.0.3，FastAPI 0.162.0，Starlette 1.10.0，httpx 0.28.1，uvicorn 0.54.0，python-docx 1.2.0，pypdf 6.21.4。时区 Asia/Shanghai。

## 1. 证据清单

| 文件 | 对应检查 | 实跑结论 |
|---|---|---|
| `unittest.log` | `python -X utf8 -m unittest discover -s tests -v` | Ran 36 tests in 3.830s；OK (skipped=5)。5 项原一期校验器用例因当前系统 Python 无 pandas **显式跳过**；其余 31 项通过。环境未装 pytest，项目不使用 pytest 作为验证依据。 |
| `smoke-http.log` | `python -X utf8 scripts/smoke_http.py --result-json _evidence/2026-12-26/model-event1-result.json` | SMOKE_OK。真实两进程经临时端口/临时数据库；无令牌模型健康检查 401，有令牌 200；应用 health 三依赖 ok；API 登录、场次、序列、告警、参数登记与模型异步作业全链路读回。 |
| `model-event1-result.json` | 上一条命令写出的模型结果快照 | 4,524 bytes。作业 `MJ-14699311988444DC8AE6` succeeded、duration_ms=5.336、40 点；q0=0、q_last=0.582987 m³/s、峰值 11.308142 m³/s @ period_index=14；状态与末态均保存。仅作为可复算链路证据，不替代冻结的四场精度回归。 |
| `regression-rerun.log` / `regression-rerun.json` | `python -X utf8 tests/regression.py --json _evidence/2026-12-26/regression-rerun.json` | 四场全 PASS；每场 DC 相对冻结基线下降 +0.000e+00，门限 0.01（不得超过）。没有修改参数、内核或黄金数据。 |
| `report-check.log` | `python -X utf8 tools/check_report.py --pdf report/青河流域洪水预报系统（二期）总结报告_草稿.pdf --expect report/build/v02-pages.json` | 27 页；`TOC_PAGE_MAP_OK: 26/26 entries match PDF`；`TEXT_QUALITY_ANCHORS_OK: 29 anchors; pages with extracted text=27/27`。另经渲染目检目录、实体表、ER 图与尾章。 |

工作目录均为 `D:\新安江模型\qinghe-forecast`。控制台使用 `PYTHONUTF8=1` / `-X utf8`。上述证据是在最终代码和报告上所得；之后没有改动已测行为或报告内容。

## 2. 日终验收口径

- **模型服务**：`calib-2023A/1.0.0` + `xaj/1.0.0`，真实 HTTP 异步提交 event1 的黄金雨量/蒸发，轮询取得终点为 succeeded 的过程线。服务仅接收版本引用，不透传参数；未提供内部令牌不能访问，包括健康检查。相同 request_id/载荷重放复用原 job_id。
- **质控**：冻结 event1 导入后暴露 5 条 P1 结构化告警：1 条缺测空值、1 条缺测 −999、1 条负值、1 条时间回退、1 条不满足 6 h 间隔（缺测按规则语义拆为 missing_value 两条）。三站各 40 点可经 API 从持久化存储读回，原始输入未被修补。
- **接口范围**：本次实跑的是 `openapi.yaml` 完整目标契约的应用只读/认证子集与独立模型子集；方案管理/激活回滚、预报流程编排、结果/指标/导出、签发更正、回放、审计、巡检调度、告警通知等未实现，也未以文档图或报告骨架冒充已实现。

## 3. 解释边界（不夸大）

1. **冷启动链路不等于精度验收。** 冒烟输入取自 event1 资料，但独立模型服务请求中的初态为全零冷启动（`initial_state_note` 已注明 `initial-cold-start`）；一期率定最优初态在冻结 `src/xaj` 回归链路中验证。因此 11.308142 m³/s 的演示峰值与观测约 274.10 m³/s 不应用于评价模型精度，也不能写成“零误差”或“精度通过”。
2. **冻结回归是历史复现。** 四场 DC 与一期基线逐位一致（0.99973805 / 0.99838771 / 0.99973017 / 0.99905639），只证明引擎/参数/黄金输入一致性；3 场率定、1 场检验，样本小，不等于对未知洪水的能力保证，event4 的 6 h 峰现时差仍须如实报告。
3. **测试跳过如实披露。** 31 项实际执行通过 + 5 项 skipped；不能表述为 36 项全部执行通过。无远端 GitHub Actions 运行证据；无 GHCR、容量或并发压测证据；Docker Compose 实跑见第 5 节。
4. **报告状态。** v0.2 是内部讨论稿：第 1–2 章为冻结事实，第 3 章需求规格说明、第 4 章领域模型初稿本次补入；第 5–7 章保留明确待补骨架，不为未完成工作预填结论。PDF 的目录为静态回填页码，不是 Word 自动域；最终页数与打印页码经渲染 PDF 复核。
5. **环境限制。** 工作区没有安装 pandas、pytest，未联网补装；原始一期两处 pandas 用例按测试自身机制 skip。文档工具将 Courier 字体替换，不影响中文与表格可读性；最终报告页数 27。冒烟使用临时数据库，没有写入生产 `var/`，没有硬编码演示口令。
6. **日期范围。** 本次完成的是任务安排中 12/26 的工程线 B3–B5 数据入库/质控/模型服务及基础工作台骨架，以及报告线第 3、4 章阶段成果。后续日期才要求的业务闭环与部署项保持待办。

## 4. 交付快照

- 报告 DOCX：912,614 bytes，SHA-256 `3FC61461B6D62A6CF31F69205AFAE434B7A24AF32D55F059CEF18AA2A6391858`。
- 报告 PDF：2,109,604 bytes，SHA-256 `7E5A1A2BB30CCBA4944B052DBD95357ECA6784AE62209BE424B2BD7332D49B1A`。
- 仓库根 `README.md` 已更新为可复现入口，包含能力、命令、冻结基线与未完成边界。

## 5. Docker Compose 容器实跑验收

本节记录 F1 的镜像构建、Compose 启动与真实 HTTP 验收；证据文件均在本目录。

### 5.1 运行环境

- 验收环境：Windows 11，Docker Desktop 4.103.0（249122，WSL2 Linux 引擎），WSL 3.0.5.0（内核 6.18.58.1-1），Docker Engine/CLI 29.10.2，Compose v5.8.1。`wsl --list --verbose` 显示 `docker-desktop` 为 VERSION 2 / Running；`docker version` 同时返回 Client 与 Server，`docker desktop status` 为 running；两个 Windows 可选功能 `Microsoft-Windows-Subsystem-Linux`、`VirtualMachinePlatform` 均启用。
- 引擎为 Docker Desktop 4.x 的 WSL2 Linux 后端；Host 为 16 vCPU、约 7.93 GB 可分配内存。已验收的是 Linux x86_64 容器，未验收 GPU/CUDA，不声称其可用。

### 5.2 容器启动暴露的镜像依赖缺口与修复

- 仓库初始 `requirements.lock` 锁 19 项；原生宿主环境可导入 FastAPI，但精简镜像以 `pip install --no-deps -r requirements.lock` 构建后，model-service 导入 FastAPI 失败并重启/不健康，backend 被健康依赖保护而未启动。
- 原始失败链路：`fastapi 0.162.0` 的包元数据要求 `opentelemetry-api>=1.44.0`，`fastapi/telemetry/_api.py` 在导入时 `from opentelemetry import context as otel_context`；镜像内报 `ModuleNotFoundError: No module named 'opentelemetry'`。`opentelemetry-sdk` 与 exporter 是可选 extras，本服务未启用 SDK 配置时不需安装；缺的是 API 运行期硬依赖。
- 修复：在 `requirements.lock` 字母序位置加入 `opentelemetry-api==1.45.2`（纯 Python wheel，依赖仅 `typing-extensions>=4.5.0`，已由 lock 满足）；在 `tests/test_deploy_assets.py` 的锁文件必需传递依赖集合加 `opentelemetry-api`，防止再漏锁。执行 `docker compose up -d --build` 重建成功，无其他源码/模型/算法改动。
- 另：第一次试探用了 `docker compose up --build --progress plain`，Compose v5.8.1 报 `unknown flag: --progress`，这是命令参数错误；改用不带 `--progress` 的 `up -d --build` 即成功构建。失败尝试/首次 unhealthy 的原始捕获文件 `docker-build-compose.log`、`docker-up.stdout.log`、`docker-up.stderr.log`、`docker-up.timing.log` 保留以便追溯；不要把它们误读为最终状态，最终构建/启动捕获为 `docker-up-2.stdout.log`、`docker-up-2.stderr.log`、`docker-up-2.timing.log`。

### 5.3 最终运行状态与真实 HTTP 黄金路径

- 最终镜像 `qinghe-forecast:day28-local`，amd64/linux，`Config.User=10001:10001`，Image ID `sha256:91267fdc93c991513bf4a104e6793469b0056e09a9f6823c25467666d622d596`，大小 309,433,523 bytes（含 Python 运行栈，不代表源码大小）。`docker compose ps`：`qinghe-forecast-backend-1` 与 `qinghe-forecast-model-service-1` 均 `Up ... (healthy)`；仅 backend 映射 `127.0.0.1:8000->8000/tcp`，model-service 仅 EXPOSE 8000-8001、无宿主映射。
- 运行事实（`container-runtime-facts.txt`）：两容器 `user=10001:10001`、`readonly=true`、`capDrop=["ALL"]`、`no-new-privileges:true`；backend 只挂 `qinghe-forecast_app-data:/data`，model-service 只挂 `qinghe-forecast_model-data:/data`。卷为本次新建的本地命名卷，启动只含种子/演示数据，后续黄金路径写入了本报告列出的业务记录；取证后 compose 保持运行。
- 最终健康（`container-health-after.json`，`checked_at=2026-12-26T13:40:42.835Z`）：`status=ok`，`database=ok`、`param_registry=ok`、`model_service=ok`（backend 通过容器网络真实调用独立模型服务），`notification_delivery=ok` 且 `pending=0 / delivered=7 / failed=0`。`curl.exe -fsS http://127.0.0.1:8000/health` 退出 0；同一时刻 `http://127.0.0.1:8000/ui/` 返回 HTTP 200、`text/html; charset=utf-8`、88,974 bytes（`container-ui-check.txt`）；未在容器路线重新驱动无头 Edge，浏览器截图仍仅属 12/28 原生证据。
- 2026-12-26 21:39:50–21:39:54（Asia/Shanghai）对 Compose 服务运行扩展后的 `scripts/smoke_day28.py --base-url http://127.0.0.1:8000 --key-prefix compose-e2e- ...`：**HTTP_E2E_OK，`pass=true`，4.657 s**。四角色真实登录；两参数集激活/切换/回滚到 calib-2023A rev4；起报成功；forecaster 签发 403；chief 退回成终态且无产品；重新起报，chief 签发不可变首版产品 `prd_f21f66f8dce243a5`（sha256 `2a931da151bee64137a6ca1b60aff28a3d3a18ae1b550c113ad77ce1a8666d98`）；对源预报回放生成新草案，40 点与全部指标逐项一致；对新草案签发更正 `prd_18cfaa37cf9847c9` 且首版不变；inspector 确认缺测 P1 告警 `QA-20261226-B8E9D6322BE0`、admin 确认 403；inspector 读监控成功且 forecaster 越权 403；admin 读审计覆盖 10 类预期动作且 inspector 越权 403。原始结果 `container-http-e2e.json`（`kind=docker-compose-http-e2e`，date=2026-12-26）与 `container-http-e2e.log`。
- 容器内监控统计：3/3 起报成功，成功率 1.0，平均 141.6317 ms，rolling DC `0.999738048391094`，缺测数 0，到报率 `null`（无观察分母）；与原生运行是不同的独立实跑，数值/ID/耗时不要求相同。审计计数：SCHEME_CREATED 2、SCHEME_ACTIVATED 2、SCHEME_ROLLED_BACK 1、FORECAST_REQUESTED 2、FORECAST_SUCCEEDED 3、FORECAST_REPLAYED 1、FORECAST_RETURNED 1、PRODUCT_ISSUED 1、PRODUCT_CORRECTION_ISSUED 1、QC_ALERT_ACKNOWLEDGED 1。
- `scripts/smoke_day28.py` 的扩展仅增加可选 `--base-url/--bootstrap-password/--key-prefix` 与结果字段，默认仍启动两个独立的本地 uvicorn。修改后原生兼容性另跑 `HTTP_E2E_OK`（10.51 s，`native-http-e2e-after-compat.json/.log`），说明默认路线未被破坏；UI 冒烟脚本未改、未在容器上重跑。

### 5.4 文件清单、复跑与边界

| 文件 | 内容 |
|---|---|
| `container-http-e2e.json` / `container-http-e2e.log` | Compose 服务真实 HTTP 黄金路径原始结果（`pass=true`, 4.657 s） |
| `container-health-after.json`、`container-ui-check.txt` | 黄金路径之后的 `/health` 与 `/ui/` 状态 |
| `container-notifications.jsonl` | 用 `docker compose cp backend:/data/notifications.jsonl` 从 app-data 卷拷出的真实通知日志：7 行，5 条 `qc_alert` + 2 条 `product_issued`（`corrected` 分别 False/True），0 失败待重试；脚本容器模式因无法直接读容器卷不自行读文件，此文件是独立取证 |
| `docker-compose-ps.txt` / `docker-compose-ps.jsonl` | 取证时两服务 healthy 与端口/镜像状态 |
| `docker-version.txt`、`docker-info.txt`、`docker-image.txt`、`docker-volumes.txt` | Docker/Compose 版本、引擎信息、镜像元数据、两命名卷 |
| `container-runtime-facts.txt` | 从 `docker inspect` 选择性输出的只读/能力/用户/端口/卷事实（未保存完整环境变量，避免把演示凭据复制进证据） |
| `docker-compose-logs.txt` | 取证时 `docker compose logs --no-color` 当前两容器日志；复核未见 Traceback/ERROR/CRITICAL/unhealthy |
| `docker-up.stdout.log` / `.stderr.log` / `.timing.log` | 首次 build/up（未修复依赖前）的原始捕获，含失败过程，仅作诊断追溯 |
| `docker-up-2.stdout.log` / `.stderr.log` / `.timing.log` | 修复后最终构建/启动捕获：重建成功、两服务 healthy |
| `native-http-e2e-after-compat.json` / `.log` | 脚本补丁后原生双进程兼容回归：`pass=true`, 10.51 s, 7 条本地 JSONL |
| `unittest-after-container-fix.log`、`contract-after-container-fix.log`、`regression-after-container-fix.log` / `.json` | 最终代码（含新增依赖断言）全量59测试、契约、四场冻结回归重跑；见根 README 摘要 |

复跑（在 `D:\新安江模型\qinghe-forecast`，Docker Desktop 已启动，默认演示卷仍为此卷）：

```powershell
docker compose ps
curl.exe -fsS http://127.0.0.1:8000/health
python -X utf8 scripts\smoke_day28.py --base-url http://127.0.0.1:8000 --bootstrap-password '<compose.yaml 中的本机演示口令>' --key-prefix compose-e2e- --result-json _evidence\2026-12-26\container-http-e2e.json
docker compose cp backend:/data/notifications.jsonl _evidence\2026-12-26\container-notifications.jsonl
docker compose logs --no-color backend model-service
```

- 该卷已被本次黄金路径写入：重跑同一 `--key-prefix` 会重放既有幂等结果，不会再次产生同样计数；若要做干净的固定计数验收，使用全新卷并明确承担清空演示数据的影响（`docker compose down -v` 会删两卷，非必要不执行）。
- **已闭合：** 本机实际 Docker 镜像构建、Compose 启动、两服务健康、Compose 服务真实 HTTP 黄金路径、容器持久卷通知文件。**未声称：** 容器内重新跑无头 Edge 截图、真实第三方 webhook、远端 GitHub Actions/CI、生产 TLS 反代、高可用/容量/压力/安全渗透、总报告 DOCX/PDF 重排；总报告仍是 v0.3 阶段稿。

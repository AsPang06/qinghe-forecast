# 课程 UC3 历史场次复盘：对比与误差分析证据

本目录保存 2026-12-29 当前工作树（Asia/Shanghai）无头 Edge 浏览器端到端实测的原始证据，对应 SRS 课程 UC3 历史场次复盘，以及 `FR-10`（结果查询）、`FR-11`（逐时段 CSV 导出）、`FR-13`（只读对比）、`FR-14`（误差分析 CSV 导出）。原始 JSON 由脚本直接写出，属于验证现场附件，不作为现行需求或测试口径定义；现行口径以 [SRS](../../docs/SRS.md) 与[测试报告](../../docs/测试报告.md) 为准。

## 文件清单

| 文件 | 说明 |
| --- | --- |
| [`ui-e2e.json`](ui-e2e.json) | 课程 UC3 历史场次复盘（对比与误差分析）浏览器实测结果：`pass=true`、`checks=23`、`screenshots=1`；`consoleErrors`、`runtimeExceptions`、`badResponses`、`failedRequests` 均为空 |
| [`ui-forecast-compare.png`](ui-forecast-compare.png) | 对比区截图：指标差值表 10 行、逐时段对比表 40 行、SVG 三条过程线 |
| [`regression-ui/ui-e2e.json`](regression-ui/ui-e2e.json) | 原基础工作台回归结果：`pass=true`、`checks=42`、`screenshots=9`；异常数组均为空 |
| [`regression-ui/ui-*.png`](regression-ui/) | 基础工作台回归的 9 张截图：`ui-schemes`、`ui-forecast-detail`、`ui-forecast-detail-top`、`ui-alerts-acknowledged`、`ui-product-issued`、`ui-replay-draft`、`ui-product-corrected`、`ui-monitoring`、`ui-audit` |

对应的 pytest、契约与浏览器日志由报告构建归档到 `report/build/`：`uc3-pytest.log`、`uc3-coverage.log`、`uc3-contract.log`、`uc3-ui-e2e.log`、`uc3-ui-regression.log`。

## 本次结果

| 检查 | 结果 |
| --- | --- |
| 自动化测试 | `87 passed, 43 subtests passed`（新增 `tests/test_uc3_review.py` 5 项），0 failed、0 skipped |
| 分支综合覆盖率 | 本次重测 `TOTAL 84%`，`coverage report -m --fail-under=80` 通过（阈值 80% 不变） |
| OpenAPI 轻量结构检查 | `operations=34 app_writes=12 schemas=75 refs=287`，`info.version` 为 `0.2.0` |
| 课程 UC3 对比与误差分析 UI | `UI_E2E_OK checks=23 screenshots=1`（脚本输出原文） |
| 基础工作台 UI 回归 | `UI_E2E_OK checks=42 screenshots=9`（脚本输出原文；不是“42/42 项”） |

`ui-e2e.json` 的关键字段：`compare.metricRows` 为 10 项指标差值（含非零 Δ）、`compare.pointRows=40`、首末时段存在非零逐点差值、`csv.file=forecast-fc_fec613d7fe2642b7-error-analysis.csv`、`csv.pointLines=40`、`csv.metricLines=12`（10 项指标 + 表头 + `na_reason` 说明）、UTF-8 BOM 为 `65279`。页面全程只读：不写库、不产生新预报或产品。

## 复跑命令

在仓库根目录执行（Windows PowerShell；Python 与 Node 可用，Edge 路径可用环境变量覆盖）：

```powershell
# 1. 自动化测试与覆盖率
python -X utf8 -m pytest tests -q
python -X utf8 -m coverage run --branch --source=src -m pytest tests
python -X utf8 -m coverage report -m --fail-under=80

# 2. OpenAPI 轻量契约检查
python -X utf8 tools/validate_contract.py

# 3. 课程 UC3 历史场次复盘对比与误差分析 UI（默认证据目录即本目录）
node scripts/ui_smoke_uc3_review.mjs

# 4. 原基础工作台 UI 回归（证据写到 regression-ui 子目录）
$env:QINGHE_EVIDENCE_DIR = '_evidence/forecast-review/regression-ui'
node scripts/ui_smoke_day28.mjs
```

脚本会自行在随机回环端口启动临时应用/模型进程并在结束时关闭；不需要预先启动服务。`QINGHE_TEST_PYTHON`、`QINGHE_EDGE_PATH`、`QINGHE_UI_WORK_DIR` 可覆盖 Python、Edge 与临时工作目录。

## 读数说明与边界

- `checks=23`、`checks=42` 是脚本实际输出的检查条数与截图数，不是通过率分子/分母；`pass=true` 表示全部检查通过。
- JSON 中的 `appUrl`、`modelUrl`（回环随机端口）与 `screenshots[].path`（当次本机路径）是原始现场记录，换机器复跑会产生新值；本目录不改写原始 JSON。
- 本次浏览器实测覆盖：两条不同方案预报的只读对比、指标与逐时段差值、SVG 对比过程线、误差分析 CSV 与逐时段 CSV 下载；不覆盖 Excel/XLSX 导出、跨事件对比、对比结果持久化，也不证明新增对比区以外的其他界面控件交互。
- 基础工作台回归为原脚本口径的 `checks=42 screenshots=9`；归档报告中“42/42 项”的旧表述仅作历史。

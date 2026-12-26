# 2026-12-26 取证索引与复核记录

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
3. **测试跳过如实披露。** 31 项实际执行通过 + 5 项 skipped；不能表述为 36 项全部执行通过。无远端 GitHub Actions 运行证据；无 Docker/GHCR、容量或并发压测证据。
4. **报告状态。** v0.2 是内部讨论稿：第 1–2 章为冻结事实，第 3 章需求规格说明、第 4 章领域模型初稿本次补入；第 5–7 章保留明确待补骨架，不为未完成工作预填结论。PDF 的目录为静态回填页码，不是 Word 自动域；最终页数与打印页码经渲染 PDF 复核。
5. **环境限制。** 工作区没有安装 pandas、pytest，未联网补装；原始一期两处 pandas 用例按测试自身机制 skip。文档工具将 Courier 字体替换，不影响中文与表格可读性；最终报告页数 27。冒烟使用临时数据库，没有写入生产 `var/`，没有硬编码演示口令。
6. **日期范围。** 本次完成的是任务安排中 12/26 的工程线 B3–B5 数据入库/质控/模型服务及基础工作台骨架，以及报告线第 3、4 章阶段成果。后续日期才要求的业务闭环与部署项保持待办。

## 4. 交付快照

- 报告 DOCX：912,614 bytes，SHA-256 `2DE37BE790BA25FCCBFF7E22B1855844E854F680946356228CAE910D85E49DAA`。本归档以同版 v0.2 构建脚本和核验页图重新生成；字节数与原快照一致，ZIP 条目时间戳使哈希不同于当时文件。
- 报告 PDF：2,109,604 bytes，SHA-256 `7E5A1A2BB30CCBA4944B052DBD95357ECA6784AE62209BE424B2BD7332D49B1A`。此文件为 12/26 原交付件，逐字节核验一致。
- 仓库根 `README.md` 已更新为可复现入口，包含能力、命令、冻结基线与未完成边界。

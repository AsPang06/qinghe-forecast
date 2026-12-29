# 课程 UC3 历史场次复盘：对比与误差分析

本目录记录只读对比、逐时段 CSV 与误差分析 CSV 的无头 Edge 验收结果。

## 关键结果

- `ui-e2e.json`：`pass=true`、`checks=23`、`screenshots=1`；`consoleErrors`、`runtimeExceptions`、`badResponses`、`failedRequests` 均为空。
- `ui-forecast-compare.png`：对比区包含 10 项指标差值、40 个时段过程线与 40 行逐时段对比。
- 误差分析 CSV：10 项指标汇总、40 行逐时段 `observed_q/sim_q/error_q/abs_error/rel_err`、UTF-8 BOM，下载文件名与校验见 `ui-e2e.json`。
- 基础工作台回归：`regression-ui/ui-e2e.json` 为 `checks=42 screenshots=9`，异常数组均为空；9 张截图见 `regression-ui/ui-*.png`。
- 页面全程只读：对比与导出不写库、不创建预报任务、不追加审计。

## 附件

- `ui-e2e.json`、`ui-forecast-compare.png`：课程 UC3 只读对比与导出验收。
- `regression-ui/ui-e2e.json`、`regression-ui/ui-*.png`：基础工作台 9 张截图与回归结果。

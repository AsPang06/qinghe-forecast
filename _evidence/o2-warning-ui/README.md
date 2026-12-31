# O2 超警预警面板浏览器取证（2026-12-31）

- 脚本：`scripts/ui_smoke_o2_warning.mjs`（在阶段 28 全链回归基础上追加 event2 预报与超警面板操作）
- 数据目录：`_probe/o2_warning_browser`（临时 SQLite 与无头 Edge profile；不提交）
- 关键结果：`UI_E2E_OK checks=47 screenshots=11`
- 触发样本：event2 预报模拟流量峰值 867.4 m3/s，达到默认 `configs/warning/thresholds.yaml` 的警戒流量 500 m3/s，生成 `flood_warnings` P1 预警 `FW-0E181F1142AB7071`
- 界面证据：
  - `ui-o2-warnings-open.png`：inspector 在“运行监控 → 超警预警”看到级别、峰值/阈值、首超时段、超警时段数、状态、通知渠道与“确认预警”按钮
  - `ui-o2-warnings-ack.png`：确认后显示“已确认”、`usr_inspector_01`、确认时间与备注“已核实超警预警，转入值守跟踪。”
- 回归输出：`ui-e2e.json`（含 47 项 checks、O2 面板前后文本与全部截图路径）
- 说明：全部截图为无头 Edge 真实页面截图；临时数据库只存在 `_probe/`，报告图 6-11 取自 `ui-o2-warnings-open.png`。

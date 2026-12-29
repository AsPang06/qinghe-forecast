# 企业微信通知时效验证

本目录记录质控 P1 告警经企业微信群机器人真实送达值班群的时延与结果。

## 关键结果

- `result.json`：`pass=true`，`delivered_channels` 含 `wecom`，通知状态为已送达。
- 时间戳：异常于 `2026-12-29T13:05:38.599Z` 投放，`13:05:38.988Z` 检出，`13:05:39.016Z` 送达，端到端约 0.417 秒。
- 告警为 `missing_value` 质控规则 P1 告警，场次 `event1`、站点 `QH-EVAP`、列 `蒸发皿EM(mm)`。
- 安全边界：通知载荷与日志不包含企业微信机器人密钥。

## 附件

- `result.json`：通知、渠道与时延原始读数。
- `latency-table.md`：时延汇总。
- `wecom-group-message.jpg`：值班群实际收到的告警截图。

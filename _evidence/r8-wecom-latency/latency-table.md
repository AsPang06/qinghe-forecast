| 阶段 | 原始时间戳 | 说明 |
|---|---|---|
| 投放异常 CSV | 2026-12-29T13:05:38.599Z | 向 inbox 写入 event1_负值.csv |
| 检测/入库/告警创建 | 2026-12-29T13:05:38.988Z | qc_alerts.detected_at（= data_batches.imported_at） |
| 首次发送成功 | 2026-12-29T13:05:39.016Z | notifications.delivered_at（企业微信 wecom 渠道） |
| 端到端时延 | 417 ms | 投放 → 群内可见 |
| 其中 检测→首次发送 | 28 ms | 通知创建 + 投递 |

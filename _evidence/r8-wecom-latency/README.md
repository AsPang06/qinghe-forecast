# R8 真实值班群告警与 5 分钟时延验证

本目录保存 R8「真实值班群告警与 5 分钟时延验证」的运行证据：应用经企业微信群机器人把质控告警投递到真实值班群，并记录「投放 → 检测/入库/告警创建 → 首次发送成功」的原始时间戳与端到端时延。

## 范围

- 通知渠道：企业微信群机器人（`msgtype=text`，校验 `errcode==0`）；密钥只从环境变量 `QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL` 读取并脱敏落日志，不写入仓库。
- 覆盖路径：发送成功（`delivered_channels` 含 `wecom`）、失败可观测与重试（`last_error`、`attempts`、`next_attempt_at`，由 `tests/test_day28.py` 覆盖）。
- 时延口径：向 inbox 投放 `event1_负值.csv`（真实质控异常）→ `qc_alerts.detected_at`（= `data_batches.imported_at`）→ `notifications.delivered_at`（企业微信首次发送成功）。

## 环境与命令

- 环境：Windows 11、Python 3.14；应用以独立 uvicorn 进程启动，临时 SQLite；预报/调度线程关闭，收件 worker 轮询 1s。
- 命令：`QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL='https://qyapi.weixin.qq.com/...key=…' python -X utf8 scripts/r8_wecom_latency_drill.py`。

## 结果

- 告警 `negative_value`（P1）真实送达：`delivered_channels = ["local_log", "wecom"]`，`pass=true`。
- 端到端时延（投放 → 群内可见）约 **0.4 秒**，远低于 5 分钟门限；分段「检测 → 首次发送」约 30ms。
- 原始时间戳见 `result.json` 与 `latency-table.md`。

## 限制与边界

- 脚本与结果均不回显、不落盘真实 webhook 密钥（`result.json` 仅保留 `key=***` 脱敏地址）。
- 真实群消息截图由值班群侧人工确认并归档于 `wecom-group-message.jpg`（企业微信群内可见机器人投递的质控告警消息）。
- 单次投递测量；未做企业微信侧限流、签名/白名单或大规模并发压力。

## 文件清单

| 文件 | 说明 |
|---|---|
| `result.json` | 投放/检测/首次发送时间戳、时延（ms/s）、渠道与 `pass` 结论（密钥已脱敏） |
| `latency-table.md` | 时延统计表（原始时间戳） |
| `wecom-group-message.jpg` | 真实值班群消息截图（企业微信群机器人投递质控告警） |

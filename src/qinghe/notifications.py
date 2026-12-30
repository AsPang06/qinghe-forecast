"""事务型通知箱：先持久化，再投递；只有已验证送达才回写。

默认本地值班日志始终启用；配置 webhook 时作为第二个独立渠道。失败保留
尝试次数/末次错误并按间隔重试，不把“已入箱”冒写为“已通知”。
"""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .governance import new_id
from .settings import Settings
from .storage import connect
from .timeutil import SHANGHAI, canonical_json, now_utc, parse_json

LOGGER = logging.getLogger("qinghe.notifications")
_FILE_LOCK = threading.Lock()


def notification_log_path(settings: Settings) -> Path:
    return settings.notification_log_path or (Path(settings.app_db_path).parent / "notifications.jsonl")


def configured_channels(settings: Settings) -> list[str]:
    channels = ["local_log"]
    if settings.notification_webhook_url:
        channels.append("webhook")
    if settings.notification_wecom_webhook_url:
        channels.append("wecom")
    return channels


def enqueue_product_notification(conn: Any, product: dict[str, Any], created_at: str) -> None:
    """由签发事务调用；通知箱行与产品/审计一起提交或一起回滚。"""
    content = product["content"]
    payload = {
        "event": "product_issued",
        "product_id": product["product_id"],
        "forecast_id": product["forecast_id"],
        "issued_by": product["issued_by"],
        "issued_at": product["issued_at"],
        "content_sha256": product["content_sha256"],
        "supersedes_product_id": product["supersedes_product_id"],
        "corrected": product["supersedes_product_id"] is not None,
        "basin_id": content["basin_id"],
        "scheme_id": content["scheme_id"],
        "forecast_kind": content["forecast_kind"],
        "opinion": product["opinion"],
    }
    conn.execute(
        """INSERT OR IGNORE INTO notifications(notification_id,event_type,entity_type,entity_id,
               payload_json,created_at,status) VALUES(?,?,?,?,?,?, 'pending')""",
        (new_id("ntf_", 16), "product_issued", "product", product["product_id"], canonical_json(payload), created_at),
    )


def enqueue_forecast_failed_notification(
    conn: Any, forecast_id: str, scheme_id: str, error_code: str, error_message: str,
    retryable: bool, attempts: int, duration_ms: float, failed_at: str,
) -> None:
    """由终失败事务调用：重试耗尽或不可重试错误必须进入通知箱，与失败状态同提交。"""
    payload = {
        "event": "forecast_failed", "forecast_id": forecast_id, "scheme_id": scheme_id,
        "error_code": error_code, "error_message": error_message, "retryable": bool(retryable),
        "attempts": int(attempts), "duration_ms": duration_ms, "failed_at": failed_at,
    }
    conn.execute(
        """INSERT OR IGNORE INTO notifications(notification_id,event_type,entity_type,entity_id,
               payload_json,created_at,status) VALUES(?,?,?,?,?,?, 'pending')""",
        (new_id("ntf_", 16), "forecast_failed", "forecast", forecast_id, canonical_json(payload), failed_at),
    )


def enqueue_flood_warning_notification(conn: Any, warning: dict[str, Any], created_at: str) -> None:
    """由超警判别事务调用：预警事件与告警记录同事务写入通知箱。"""
    payload = {
        "event": "flood_warning",
        "warning_id": warning["warning_id"],
        "source_kind": warning.get("source_kind"),
        "source_id": warning.get("source_id"),
        "event_id": warning.get("event_id"),
        "forecast_id": warning.get("forecast_id"),
        "station_code": warning.get("station_code"),
        "metric": warning.get("metric"),
        "level_code": warning.get("level_code"),
        "level_name": warning.get("level_name"),
        "severity": warning.get("severity"),
        "threshold": warning.get("threshold"),
        "peak_value": warning.get("peak_value"),
        "triggered_at": warning.get("triggered_at"),
        "periods_exceeded": warning.get("periods_exceeded"),
        "message": warning.get("message"),
        "detected_at": warning.get("detected_at"),
    }
    conn.execute(
        """INSERT OR IGNORE INTO notifications(notification_id,event_type,entity_type,entity_id,
               payload_json,created_at,status) VALUES(?,?,?,?,?,?, 'pending')""",
        (new_id("ntf_", 16), "flood_warning", "flood_warning", warning["warning_id"],
         canonical_json(payload), created_at),
    )


def ensure_alert_notifications(db_path: str, now: str | None = None) -> int:
    """为尚未通知的告警补建通知箱行（启动与每次巡检幂等）。"""
    now = now or now_utc()
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            alerts = conn.execute("SELECT * FROM qc_alerts WHERE notified_at IS NULL").fetchall()
            added = 0
            for alert in alerts:
                payload = {
                    "event": "qc_alert", "alert_id": alert["alert_id"], "batch_id": alert["batch_id"],
                    "event_id": alert["event_id"], "obs_time": alert["obs_time"],
                    "station_code": alert["station_code"], "column_name": alert["column_name"],
                    "rule_code": alert["rule_code"], "severity": alert["severity"], "message": alert["message"],
                    "detected_at": alert["detected_at"],
                }
                cur = conn.execute(
                    """INSERT OR IGNORE INTO notifications(notification_id,event_type,entity_type,entity_id,
                           payload_json,created_at,status) VALUES(?,?,?,?,?,?, 'pending')""",
                    (new_id("ntf_", 16), "qc_alert", "qc_alert", alert["alert_id"], canonical_json(payload), now),
                )
                added += cur.rowcount
            conn.commit()
            return added
        except BaseException:
            conn.rollback()
            raise


def _deliver_local(settings: Settings, payload: dict[str, Any]) -> None:
    path = notification_log_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = canonical_json({"delivered_at": now_utc(), "channel": "local_log", "payload": payload})
    with _FILE_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
            handle.flush()
    LOGGER.info("notification %s", line)


def _deliver_webhook(settings: Settings, payload: dict[str, Any]) -> None:
    url = settings.notification_webhook_url
    if not url:
        raise RuntimeError("webhook not configured")
    body = canonical_json({"delivered_at": now_utc(), "channel": "webhook", "payload": payload}).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "qinghe-forecast-notifier/1.0"},
    )
    with urllib.request.urlopen(request, timeout=settings.notification_webhook_timeout_seconds) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError(f"webhook HTTP {response.status}")


# ---------------------------------------------------------------------------
# R8：企业微信群机器人渠道。地址形如 https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…，
# 密钥只存环境变量；日志与错误绝不回显完整 URL。
# ---------------------------------------------------------------------------

_WECOM_KEY_RE = re.compile(r"(key=)[^&\s]+")


def redact_wecom_url(url: str) -> str:
    """把企业微信 webhook 地址里的密钥替换为 ***，用于日志与错误摘要。"""
    return _WECOM_KEY_RE.sub(r"\1***", url)


def _display_time(value: Any) -> str:
    if not value:
        return "—"
    try:
        instant = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return instant.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return str(value)


def _short(value: Any) -> str:
    text = str(value or "")
    return f"{text[:12]}…{text[-4:]}" if len(text) > 18 else text


def format_wecom_message(payload: dict[str, Any]) -> str:
    """把通知载荷转成可辨识的中文告警文案（企业微信 text 消息体）。"""
    event = payload.get("event")
    if event == "qc_alert":
        column = payload.get("column_name")
        lines = [
            f"【青河洪水预报 · 质控告警 {payload.get('severity') or ''}】".rstrip(),
            f"场次 {payload.get('event_id') or '—'} · 站点 {payload.get('station_code') or '—'}" + (f" · 列 {column}" if column else ""),
            f"规则 {payload.get('rule_code') or '—'}" + (f"：{payload.get('message')}" if payload.get("message") else ""),
            f"检测时间 {_display_time(payload.get('detected_at'))}",
        ]
    elif event == "forecast_failed":
        lines = [
            "【青河洪水预报 · 预报失败】",
            f"预报 {_short(payload.get('forecast_id'))} · 方案 {_short(payload.get('scheme_id'))}",
            f"错误 {payload.get('error_code') or '—'}（{'可重试' if payload.get('retryable') else '不可重试'}）",
            str(payload.get("error_message") or ""),
        ]
    elif event == "product_issued":
        lines = [
            f"【青河洪水预报 · 产品{'更正' if payload.get('corrected') else '首次签发'}】",
            f"产品 {_short(payload.get('product_id'))} · 预报 {_short(payload.get('forecast_id'))}",
            f"签发人 {payload.get('issued_by') or '—'} · 摘要 {_short(payload.get('content_sha256'))}",
        ]
    elif event == "flood_warning":
        lines = [
            f"【青河洪水预报 · 超警预警 {payload.get('level_name') or payload.get('level_code') or ''}】".rstrip(),
            f"预警 {_short(payload.get('warning_id'))} · 场次 {payload.get('event_id') or '—'} · 站点 {payload.get('station_code') or '—'}",
            f"模拟峰值 {payload.get('peak_value')} m3/s ≥ 阈值 {payload.get('threshold')} m3/s"
            + (f"（超阈值 {payload.get('periods_exceeded')} 个时段）" if payload.get("periods_exceeded") is not None else ""),
            f"首次超阈值 {_display_time(payload.get('triggered_at'))} · 判别时间 {_display_time(payload.get('detected_at'))}",
        ]
    else:
        lines = ["【青河洪水预报 · 通知】", str(event)]
    return "\n".join(line for line in lines if line.strip())


def _deliver_wecom(settings: Settings, payload: dict[str, Any]) -> None:
    url = settings.notification_wecom_webhook_url
    if not url:
        raise RuntimeError("wecom webhook not configured")
    message = format_wecom_message(payload)
    body = json.dumps({"msgtype": "text", "text": {"content": message}}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "qinghe-forecast-notifier/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.notification_webhook_timeout_seconds) as response:
            raw = response.read().decode("utf-8", "replace")
    except Exception as exc:
        # 网络/HTTP 错误只保留类型，绝不回显含密钥的 URL 或认证头。
        raise RuntimeError(f"wecom send failed: {type(exc).__name__}") from exc
    try:
        result = json.loads(raw)
    except ValueError as exc:
        raise RuntimeError("wecom response not JSON") from exc
    errcode = result.get("errcode")
    if errcode not in (0, "0"):
        raise RuntimeError(f"wecom errcode={errcode} errmsg={str(result.get('errmsg', ''))[:120]}")


def _retry_after(now: str, retry_seconds: float) -> str:
    instant = datetime.fromisoformat(now.replace("Z", "+00:00")).astimezone(timezone.utc)
    return (instant + timedelta(seconds=retry_seconds)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def dispatch_notifications(settings: Settings, limit: int = 100) -> dict[str, int]:
    """投递到期的待发/重试事件；每渠道单独验证，部分失败也保留证据。"""
    db_path = str(settings.app_db_path)
    now = now_utc()
    result = {"delivered": 0, "failed": 0}
    with closing(connect(db_path)) as conn:
        rows = conn.execute(
            """SELECT * FROM notifications
               WHERE status IN ('pending','failed') AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
               ORDER BY created_at,notification_id LIMIT ?""",
            (now, limit),
        ).fetchall()
    for row in rows:
        payload = parse_json(row["payload_json"])
        already = parse_json(row["delivered_channels_json"]) or []
        attempted = now_utc()
        error: str | None = None
        for channel in configured_channels(settings):
            if channel in already:
                continue
            try:
                if channel == "local_log":
                    _deliver_local(settings, payload)
                elif channel == "webhook":
                    _deliver_webhook(settings, payload)
                elif channel == "wecom":
                    _deliver_wecom(settings, payload)
                else:
                    raise RuntimeError("unknown notification channel")
                already.append(channel)
            except Exception as exc:
                # 错误只保留可诊断摘要，不记录 URL 凭据、响应正文或堆栈。
                error = f"{channel}: {type(exc).__name__}: {str(exc)[:160]}"
        complete = all(channel in already for channel in configured_channels(settings))
        status = "delivered" if complete else "failed"
        with closing(connect(db_path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    """UPDATE notifications SET status=?,attempts=attempts+1,last_attempt_at=?,
                           delivered_at=CASE WHEN ?='delivered' THEN COALESCE(delivered_at,?) ELSE NULL END,
                           next_attempt_at=?,last_error=?,delivered_channels_json=? WHERE notification_id=?""",
                    (status, attempted, status, attempted, None if complete else _retry_after(attempted, settings.notification_retry_seconds),
                     error, canonical_json(already), row["notification_id"]),
                )
                if row["event_type"] == "qc_alert" and already:
                    conn.execute(
                        """UPDATE qc_alerts SET notified_at=COALESCE(notified_at,?),notification_channels=?
                           WHERE alert_id=?""",
                        (attempted, canonical_json(already), row["entity_id"]),
                    )
                elif row["event_type"] == "flood_warning" and already:
                    conn.execute(
                        """UPDATE flood_warnings SET notified_at=COALESCE(notified_at,?),notification_channels=?
                           WHERE warning_id=?""",
                        (attempted, canonical_json(already), row["entity_id"]),
                    )
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        result[status] += 1
    return result

"""事务型通知箱：先持久化，再投递；只有已验证送达才回写。

默认本地值班日志始终启用；配置 webhook 时作为第二个独立渠道。失败保留
尝试次数/末次错误并按间隔重试，不把“已入箱”冒写为“已通知”。
"""
from __future__ import annotations

import logging
import threading
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .governance import new_id
from .settings import Settings
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json

LOGGER = logging.getLogger("qinghe.notifications")
_FILE_LOCK = threading.Lock()


def notification_log_path(settings: Settings) -> Path:
    return settings.notification_log_path or (Path(settings.app_db_path).parent / "notifications.jsonl")


def configured_channels(settings: Settings) -> list[str]:
    channels = ["local_log"]
    if settings.notification_webhook_url:
        channels.append("webhook")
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
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        result[status] += 1
    return result

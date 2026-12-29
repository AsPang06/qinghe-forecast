"""质控告警确认与按业务日聚合的运行监控（业务闭环阶段 C5/C6）。"""
from __future__ import annotations

import math
from contextlib import closing
from datetime import date as date_type, datetime, time, timedelta, timezone
from typing import Any

from .errors import ApiError
from .governance import (
    Actor, append_audit, payload_hash, read_idempotent, save_idempotent, validate_idempotency_key,
)
from .storage import connect
from .timeutil import SHANGHAI, now_utc, parse_json


def alert_view(row: Any) -> dict[str, Any]:
    return {
        "alert_id": row["alert_id"], "batch_id": row["batch_id"], "event_id": row["event_id"],
        "obs_time": row["obs_time"], "station_code": row["station_code"], "column_name": row["column_name"],
        "rule_code": row["rule_code"], "severity": row["severity"], "message": row["message"],
        "status": row["status"], "detected_at": row["detected_at"], "notified_at": row["notified_at"],
        "notification_channels": parse_json(row["notification_channels"]) or [],
        "acknowledged_by": row["acknowledged_by"], "acknowledged_at": row["acknowledged_at"], "note": row["note"],
    }


def acknowledge_alert(
    db_path: str, actor: Actor, alert_id: str, note: str | None, key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """确认只改变告警工作流，原观测、批次、过程线和先前审计均不动。"""
    idem_key = validate_idempotency_key(key)
    if note is not None:
        note = note.strip() or None
        if len(note or "") > 500:
            raise ApiError(422, "VALIDATION_ERROR", "确认备注不能超过 500 个字符", {
                "issues": [{"field": "note", "reason": "too_long"}],
            })
    request_sha = payload_hash({"alert_id": alert_id, "note": note})
    scope = f"qc.alert.acknowledge:{alert_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            alert = conn.execute("SELECT * FROM qc_alerts WHERE alert_id=?", (alert_id,)).fetchone()
            if alert is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的质控告警不存在")
            if alert["status"] != "open":
                raise ApiError(409, "STATE_CONFLICT", "只有未确认的打开告警可以确认", {
                    "alert_id": alert_id, "current_status": alert["status"],
                })
            now = now_utc()
            append_audit(
                conn, actor=actor, action="QC_ALERT_ACKNOWLEDGED", entity_type="qc_alert", entity_id=alert_id,
                from_state="open", to_state="acknowledged", reason=note,
                details={
                    "alert_id": alert_id, "batch_id": alert["batch_id"], "event_id": alert["event_id"],
                    "rule_code": alert["rule_code"], "severity": alert["severity"], "note": note,
                },
                request_id=request_id, occurred_at=now,
            )
            changed = conn.execute(
                """UPDATE qc_alerts SET status='acknowledged', acknowledged_by=?, acknowledged_at=?, note=?
                   WHERE alert_id=? AND status='open'""",
                (actor.user_id, now, note, alert_id),
            )
            if changed.rowcount != 1:
                raise ApiError(409, "STATE_CONFLICT", "告警状态已改变，请重新读取")
            row = conn.execute("SELECT * FROM qc_alerts WHERE alert_id=?", (alert_id,)).fetchone()
            body = alert_view(row)
            # audit_id 不属于 QcAlert 契约，不渗入响应；审计表可反查实体与时间。
            headers: dict[str, str] = {}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, headers, now)
            conn.commit()
            return 200, body, headers
        except BaseException:
            conn.rollback()
            raise


def _business_bounds(day: date_type) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=SHANGHAI)
    return start, start + timedelta(days=1)


def _iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def get_daily_monitoring(db_path: str, day: date_type, *, rolling_days: int = 7) -> dict[str, Any]:
    """全部指标从不可变业务事实计算；无样本时用 null，不伪造零观测 DC。

    - 预报归属：按创建时间的 Asia/Shanghai 业务日；成功率 = 成功数 / 全部任务，
      平均耗时仅平均成功任务的已记录 duration_ms。
    - 到达率：该日已入库观测单元中 ``value_status='observed'`` 且
      ``qc_status in ('passed','warning')`` 的占比；缺测数 = ``value_status='missing'``
      的入库单元数。包含隔离来报以反映真实接收质量，正式计算仍只读已验收批次。
    - 滚动 DC：截至该日（含）最近 ``rolling_days``（默认 7）个自然日内创建且已成功的
      历史回放/业务预报中，非空 DC 的算术平均；没有带实测指标的成功预报时为 null。
    """
    day_start, day_end = _business_bounds(day)
    start_utc, end_utc = _iso_utc(day_start), _iso_utc(day_end)
    if isinstance(rolling_days, bool) or not isinstance(rolling_days, int) or rolling_days < 1:
        raise ValueError("rolling_days 必须为正整数")
    rolling_start = _iso_utc(day_start - timedelta(days=rolling_days - 1))
    generated_at = now_utc()
    with closing(connect(db_path)) as conn:
        forecasts = conn.execute(
            """SELECT task_status, duration_ms, metrics.dc AS dc, metrics.forecast_id AS has_metrics
               FROM forecasts LEFT JOIN forecast_metrics AS metrics ON metrics.forecast_id=forecasts.forecast_id
               WHERE created_at >= ? AND created_at < ?""",
            (start_utc, end_utc),
        ).fetchall()
        total = len(forecasts)
        succeeded = [row for row in forecasts if row["task_status"] == "succeeded"]
        durations = [float(row["duration_ms"]) for row in succeeded if row["duration_ms"] is not None]
        success_rate = (len(succeeded) / total) if total else None
        avg_duration = (sum(durations) / len(durations)) if durations else None
        rolling_rows = conn.execute(
            """SELECT metrics.dc AS dc FROM forecasts JOIN forecast_metrics AS metrics
               ON metrics.forecast_id=forecasts.forecast_id
               WHERE forecasts.task_status='succeeded' AND forecasts.created_at >= ?
                 AND forecasts.created_at < ? AND metrics.dc IS NOT NULL""",
            (rolling_start, end_utc),
        ).fetchall()
        dcs = [float(row["dc"]) for row in rolling_rows if row["dc"] is not None and math.isfinite(float(row["dc"]))]
        rolling_dc = (sum(dcs) / len(dcs)) if dcs else None
        observations = conn.execute(
            """SELECT value_status, qc_status FROM observations
               WHERE datetime(obs_time) >= datetime(?) AND datetime(obs_time) < datetime(?)""",
            (start_utc, end_utc),
        ).fetchall()
    arrived = sum(
        1 for row in observations
        if row["value_status"] == "observed" and row["qc_status"] in ("passed", "warning")
    )
    missing = sum(1 for row in observations if row["value_status"] == "missing")
    return {
        "date": day.isoformat(),
        "timezone": "Asia/Shanghai",
        "data_arrival_rate": (arrived / len(observations)) if observations else None,
        "missing_count": missing,
        "forecast_total": total,
        "forecast_succeeded": len(succeeded),
        "forecast_success_rate": success_rate,
        "avg_duration_ms": avg_duration,
        "rolling_dc": rolling_dc,
        "generated_at": generated_at,
    }

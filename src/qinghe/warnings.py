"""超警自动判别与预警推送（选做 O2）。

预报成功落库时，在同一事务内把模拟流量过程与可配置阈值（`configs/warning/thresholds.yaml`）
比较；达到或超过某级阈值即生成不可删除的 `flood_warnings` 记录并写入通知箱，
由 `OperationsWorker` 沿用本地 JSONL / webhook / 企业微信渠道投递。阈值与级别
来自配置，不在代码中写死；历史/既有预报与产品不被改写。
"""
from __future__ import annotations

import hashlib
import math
import os
from contextlib import closing
from pathlib import Path
from typing import Any

import yaml

from .config import ROOT
from .errors import ApiError
from .governance import (
    Actor, append_audit, payload_hash, read_idempotent, save_idempotent, validate_idempotency_key,
)
from .notifications import enqueue_flood_warning_notification
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json

DEFAULT_WARNING_CONFIG = ROOT / "configs" / "warning" / "thresholds.yaml"
WARNING_METRICS = ("flow_m3s",)


def warning_config_path() -> Path:
    override = os.environ.get("QINGHE_WARNING_THRESHOLDS_PATH", "").strip()
    return Path(override) if override else DEFAULT_WARNING_CONFIG


def validate_warning_config(doc: object, source: str = "<memory>") -> dict[str, Any]:
    """校验超警阈值配置；非法阈值/级别阻止服务带病启动。"""
    if not isinstance(doc, dict) or doc.get("schema_version") != 1:
        raise ValueError(f"{source}: schema_version 必须为 1")
    name = doc.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{source}: name 必须为非空字符串")
    station_code = doc.get("station_code")
    if not isinstance(station_code, str) or not station_code.strip():
        raise ValueError(f"{source}: station_code 必须为非空字符串")
    metric = doc.get("metric")
    if metric not in WARNING_METRICS:
        raise ValueError(f"{source}: metric 仅支持 {', '.join(WARNING_METRICS)}")
    unit = doc.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError(f"{source}: unit 必须为非空字符串")
    levels = doc.get("levels")
    if not isinstance(levels, list) or not levels:
        raise ValueError(f"{source}: levels 必须为非空列表")
    normalized: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    previous_threshold: float | None = None
    for index, level in enumerate(levels):
        if not isinstance(level, dict):
            raise ValueError(f"{source}: levels[{index}] 必须为映射")
        code = level.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError(f"{source}: levels[{index}].code 必须为非空字符串")
        if code in seen_codes:
            raise ValueError(f"{source}: levels.code 重复：{code}")
        seen_codes.add(code)
        level_name = level.get("name")
        if not isinstance(level_name, str) or not level_name.strip():
            raise ValueError(f"{source}: levels[{index}].name 必须为非空字符串")
        threshold = level.get("threshold")
        if (
            isinstance(threshold, bool) or not isinstance(threshold, (int, float))
            or not math.isfinite(float(threshold)) or float(threshold) <= 0
        ):
            raise ValueError(f"{source}: levels[{index}].threshold 必须为正的有限数")
        threshold = float(threshold)
        if previous_threshold is not None and threshold <= previous_threshold:
            raise ValueError(f"{source}: levels 阈值必须按升序严格递增")
        previous_threshold = threshold
        severity = level.get("severity", "P1")
        if severity not in ("P1", "P2"):
            raise ValueError(f"{source}: levels[{index}].severity 必须为 P1 或 P2")
        message = level.get("message") or f"模拟流量达到或超过{level_name}"
        if not isinstance(message, str) or not message.strip():
            raise ValueError(f"{source}: levels[{index}].message 必须为非空字符串")
        normalized.append({
            "code": code.strip(), "name": level_name.strip(), "threshold": threshold,
            "severity": severity, "message": message.strip(),
        })
    return {
        "schema_version": 1, "name": name.strip(), "station_code": station_code.strip(),
        "metric": metric, "unit": unit.strip(), "levels": normalized,
    }


def load_warning_config(path: Path | str | None = None) -> dict[str, Any]:
    source = Path(path) if path is not None else warning_config_path()
    try:
        doc = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError(f"{source}: 无法读取超警阈值配置：{exc}") from exc
    return validate_warning_config(doc, source=str(source))


def validate_warning_thresholds() -> dict[str, Any]:
    """启动引导入口：显式校验超警阈值配置。"""
    return load_warning_config()


def warning_id_for(source_kind: str, source_id: str, station_code: str, metric: str, level_code: str) -> str:
    digest = hashlib.sha256(f"{source_kind}|{source_id}|{station_code}|{metric}|{level_code}".encode("utf-8")).hexdigest()
    return f"FW-{digest[:16].upper()}"


def warning_view(row: Any) -> dict[str, Any]:
    return {
        "warning_id": row["warning_id"], "source_kind": row["source_kind"], "source_id": row["source_id"],
        "event_id": row["event_id"], "forecast_id": row["forecast_id"], "station_code": row["station_code"],
        "metric": row["metric"], "level_code": row["level_code"], "level_name": row["level_name"],
        "severity": row["severity"], "threshold": row["threshold"], "peak_value": row["peak_value"],
        "triggered_at": row["triggered_at"], "periods_exceeded": int(row["periods_exceeded"]),
        "message": row["message"], "status": row["status"], "detected_at": row["detected_at"],
        "notified_at": row["notified_at"],
        "notification_channels": parse_json(row["notification_channels"]) or [],
        "acknowledged_by": row["acknowledged_by"], "acknowledged_at": row["acknowledged_at"], "note": row["note"],
    }


def evaluate_forecast_warnings(
    conn: Any,
    *,
    forecast_id: str,
    event_id: str | None,
    timestamps: list[str],
    values: list[Any],
    detected_at: str,
    config: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """在调用方事务内对一段模拟流量做超警判别；达到最高超阈值级别时写入告警与通知箱。"""
    warning_config = config or load_warning_config()
    pairs: list[tuple[int, str, float]] = []
    for index, (stamp, raw) in enumerate(zip(timestamps, values)):
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        value = float(raw)
        if math.isfinite(value):
            pairs.append((index, str(stamp), value))
    if not pairs:
        return None
    peak_index, _, peak_value = max(pairs, key=lambda item: (item[2], -item[0]))
    reached: dict[str, Any] | None = None
    for level in warning_config["levels"]:
        if peak_value >= float(level["threshold"]):
            reached = level
    if reached is None:
        return None
    threshold = float(reached["threshold"])
    exceeded = [item for item in pairs if item[2] >= threshold]
    triggered_at = exceeded[0][1]
    periods_exceeded = len(exceeded)
    station_code = warning_config["station_code"]
    metric = warning_config["metric"]
    unit = warning_config["unit"]
    level_code = str(reached["code"])
    warning_id = warning_id_for("forecast", forecast_id, station_code, metric, level_code)
    event_label = f"场次 {event_id} · " if event_id else ""
    message = (
        f"超警预警 | {reached['name']}（{level_code}） | {event_label}预报 {forecast_id} | "
        f"模拟峰值 {peak_value:g} {unit} ≥ 阈值 {threshold:g} {unit} | "
        f"首次超阈值 {triggered_at} | 超阈值 {periods_exceeded} 个时段"
    )
    cur = conn.execute(
        """INSERT OR IGNORE INTO flood_warnings(
               warning_id,source_kind,source_id,event_id,forecast_id,station_code,metric,level_code,level_name,
               severity,threshold,peak_value,triggered_at,periods_exceeded,message,status,detected_at,
               notified_at,acknowledged_by,acknowledged_at,note,notification_channels)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'open',?,NULL,NULL,NULL,NULL,'[]')""",
        (
            warning_id, "forecast", forecast_id, event_id, forecast_id, station_code, metric, level_code,
            reached["name"], reached["severity"], threshold, peak_value, triggered_at, periods_exceeded,
            message, detected_at,
        ),
    )
    if cur.rowcount == 1:
        enqueue_flood_warning_notification(conn, {
            "warning_id": warning_id, "source_kind": "forecast", "source_id": forecast_id,
            "event_id": event_id, "forecast_id": forecast_id, "station_code": station_code,
            "metric": metric, "level_code": level_code, "level_name": reached["name"],
            "severity": reached["severity"], "threshold": threshold, "peak_value": peak_value,
            "triggered_at": triggered_at, "periods_exceeded": periods_exceeded, "message": message,
            "detected_at": detected_at,
        }, detected_at)
    row = conn.execute("SELECT * FROM flood_warnings WHERE warning_id=?", (warning_id,)).fetchone()
    return warning_view(row) if row is not None else None


def list_warnings(
    db_path: str, *, status: str | None = None, event_id: str | None = None,
    source_kind: str | None = None, limit: int = 50, offset: int = 0,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    for column, value in (("status", status), ("event_id", event_id), ("source_kind", source_kind)):
        if value is not None:
            clauses.append(f"{column}=?")
            params.append(value)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with closing(connect(db_path)) as conn:
        total = conn.execute(f"SELECT COUNT(*) AS n FROM flood_warnings{where}", params).fetchone()["n"]
        rows = conn.execute(
            f"SELECT * FROM flood_warnings{where} ORDER BY detected_at DESC,warning_id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    return {"items": [warning_view(row) for row in rows], "total": int(total), "limit": limit, "offset": offset}


def acknowledge_warning(
    db_path: str, actor: Actor, warning_id: str, note: str | None, key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """确认只改变预警工作流，原始预报、过程线、通知记录与既有审计均不删除。"""
    idem_key = validate_idempotency_key(key)
    if note is not None:
        note = note.strip() or None
        if len(note or "") > 500:
            raise ApiError(422, "VALIDATION_ERROR", "确认备注不能超过 500 个字符", {
                "issues": [{"field": "note", "reason": "too_long"}],
            })
    request_sha = payload_hash({"warning_id": warning_id, "note": note})
    scope = f"flood.warning.acknowledge:{warning_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            warning = conn.execute("SELECT * FROM flood_warnings WHERE warning_id=?", (warning_id,)).fetchone()
            if warning is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的超警预警不存在")
            if warning["status"] != "open":
                raise ApiError(409, "STATE_CONFLICT", "只有未确认的打开预警可以确认", {
                    "warning_id": warning_id, "current_status": warning["status"],
                })
            now = now_utc()
            append_audit(
                conn, actor=actor, action="FLOOD_WARNING_ACKNOWLEDGED", entity_type="flood_warning",
                entity_id=warning_id, from_state="open", to_state="acknowledged", reason=note,
                details={
                    "warning_id": warning_id, "forecast_id": warning["forecast_id"],
                    "event_id": warning["event_id"], "level_code": warning["level_code"],
                    "severity": warning["severity"], "note": note,
                },
                request_id=request_id, occurred_at=now,
            )
            changed = conn.execute(
                """UPDATE flood_warnings SET status='acknowledged', acknowledged_by=?, acknowledged_at=?, note=?
                   WHERE warning_id=? AND status='open'""",
                (actor.user_id, now, note, warning_id),
            )
            if changed.rowcount != 1:
                raise ApiError(409, "STATE_CONFLICT", "预警状态已改变，请重新读取")
            row = conn.execute("SELECT * FROM flood_warnings WHERE warning_id=?", (warning_id,)).fetchone()
            body = warning_view(row)
            headers: dict[str, str] = {}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, headers, now)
            conn.commit()
            return 200, body, headers
        except BaseException:
            conn.rollback()
            raise


def ensure_warning_notifications(db_path: str, now: str | None = None) -> int:
    """为尚未投递的超警预警补建通知箱行（启动与每次巡检幂等）。"""
    now = now or now_utc()
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            rows = conn.execute("SELECT * FROM flood_warnings WHERE notified_at IS NULL").fetchall()
            added = 0
            for row in rows:
                existing = conn.execute(
                    "SELECT 1 FROM notifications WHERE event_type='flood_warning' AND entity_id=?",
                    (row["warning_id"],),
                ).fetchone()
                if existing is not None:
                    continue
                payload = {
                    "event": "flood_warning", "warning_id": row["warning_id"],
                    "source_kind": row["source_kind"], "source_id": row["source_id"],
                    "event_id": row["event_id"], "forecast_id": row["forecast_id"],
                    "station_code": row["station_code"], "metric": row["metric"],
                    "level_code": row["level_code"], "level_name": row["level_name"],
                    "severity": row["severity"], "threshold": row["threshold"],
                    "peak_value": row["peak_value"], "triggered_at": row["triggered_at"],
                    "periods_exceeded": int(row["periods_exceeded"]), "message": row["message"],
                    "detected_at": row["detected_at"],
                }
                cur = conn.execute(
                    """INSERT OR IGNORE INTO notifications(notification_id,event_type,entity_type,entity_id,
                           payload_json,created_at,status) VALUES(?,?,?,?,?,?, 'pending')""",
                    (f"ntf_fw_{hashlib.sha256(row['warning_id'].encode()).hexdigest()[:16]}",
                     "flood_warning", "flood_warning", row["warning_id"], canonical_json(payload), now),
                )
                added += cur.rowcount
            conn.commit()
            return added
        except BaseException:
            conn.rollback()
            raise


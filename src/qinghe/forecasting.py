"""预报受理、冻结快照、结果查询与任务终态回填（核心业务贯通阶段，C2/C3）。

受理只做本地校验并持久化 queued 任务；真实模型计算由独立模型服务完成，
应用侧后台线程只负责提交/轮询/校验/回填。任何失败只落脱敏错误，不产生
半截 points/metrics，因此失败任务不可能成为可签发产品。
"""
from __future__ import annotations

import csv
import hashlib
import io
import math
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from .errors import ApiError
from .governance import (
    Actor, SYSTEM_ACTOR, append_audit, new_id, payload_hash, read_idempotent,
    save_idempotent, validate_idempotency_key, validation_error,
)
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json

STATIONS = {"rain": "QH-AREA", "evap": "QH-EVAP", "q": "QH-OUTLET"}
STATE_KEYS = ("WU", "WL", "WD", "S", "QS", "QI", "QG")
METRIC_KEYS = (
    "dc", "rmse", "kge", "peak_obs_m3s", "peak_sim_m3s", "peak_err_pct", "peak_time_err_h",
    "runoff_depth_obs_mm", "runoff_depth_sim_mm", "runoff_depth_err_pct",
)
POINT_VALUE_KEYS = (
    "sim_q_m3s", "q_in_m3s", "qs_m3s", "qi_m3s", "qg_m3s", "r_mm", "e_mm", "w_mm", "s_mm",
)
STEP = timedelta(hours=6)


def parse_instant(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timezone required")
    return parsed.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# 视图
# ---------------------------------------------------------------------------

def _error_view(row: Any) -> dict[str, Any] | None:
    if row["task_status"] != "failed" or row["error_code"] is None:
        return None
    return {"code": row["error_code"], "message": row["error_message"], "retryable": bool(row["error_retryable"])}


def forecast_summary(row: Any) -> dict[str, Any]:
    return {
        "forecast_id": row["forecast_id"],
        "scheme_id": row["scheme_id"],
        "scheme_revision": int(row["scheme_revision"]),
        "forecast_kind": row["forecast_kind"],
        "priority": row["priority"],
        "task_status": row["task_status"],
        "publish_status": row["publish_status"],
        "replay_of_forecast_id": row["replay_of_forecast_id"],
        "requested_by": row["requested_by"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "attempt_count": int(row["attempt_count"]),
        "duration_ms": row["duration_ms"],
        "error": _error_view(row),
        "audit_id": row["audit_id"],
        "request_id": row["request_id"],
    }


def _versions_view(row: Any) -> dict[str, Any]:
    return {
        "model_name": row["frozen_model_name"],
        "model_version": row["frozen_model_version"],
        "param_set_name": row["frozen_param_set_name"],
        "param_set_version": row["frozen_param_set_version"],
        "yaml_sha256": row["frozen_yaml_sha256"],
    }


def _snapshot_ref(snapshot: Any) -> dict[str, Any]:
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "event_id": snapshot["event_id"],
        "payload_sha256": snapshot["payload_sha256"],
        "created_at": snapshot["created_at"],
    }


def _metrics_view(row: Any) -> dict[str, Any]:
    return {**{key: row[key] for key in METRIC_KEYS}, "na_reason": row["na_reason"]}


def _point_view(row: Any) -> dict[str, Any]:
    return {
        "period_index": int(row["period_index"]),
        "timestamp": row["timestamp"],
        "rain_mm": row["rain_mm"],
        "evap_mm": row["evap_mm"],
        "observed_q_m3s": row["observed_q_m3s"],
        "sim_q_m3s": row["sim_q_m3s"],
        "q_in_m3s": row["q_in_m3s"],
        "qs_m3s": row["qs_m3s"],
        "qi_m3s": row["qi_m3s"],
        "qg_m3s": row["qg_m3s"],
        "r_mm": row["r_mm"],
        "e_mm": row["e_mm"],
        "w_mm": row["w_mm"],
        "s_mm": row["s_mm"],
    }


def list_forecasts(
    db_path: str, *, task_status: str | None = None, publish_status: str | None = None,
    scheme_id: str | None = None, limit: int = 20, offset: int = 0,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    for column, value in (("task_status", task_status), ("publish_status", publish_status), ("scheme_id", scheme_id)):
        if value is not None:
            clauses.append(f"{column}=?")
            params.append(value)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with closing(connect(db_path)) as conn:
        total = conn.execute(f"SELECT COUNT(*) AS n FROM forecasts{where}", params).fetchone()["n"]
        rows = conn.execute(
            f"SELECT * FROM forecasts{where} ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    return {"items": [forecast_summary(row) for row in rows], "total": int(total), "limit": limit, "offset": offset}


def accuracy_grade(dc_value: float, thresholds: tuple[float, float, float] = (0.90, 0.70, 0.50)) -> str:
    """应用层精度等级标签；只改变展示文字，不修改冻结的 xaj 数值内核。"""
    first, second, third = thresholds
    if dc_value >= first:
        return "甲级"
    if dc_value >= second:
        return "乙级"
    if dc_value >= third:
        return "丙级"
    return "不及格"


def get_forecast_detail(
    db_path: str, forecast_id: str, *, accuracy_grade_thresholds: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    with closing(connect(db_path)) as conn:
        row = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        if row is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
        snapshot = conn.execute("SELECT * FROM input_snapshots WHERE snapshot_id=?", (row["snapshot_id"],)).fetchone()
        detail = forecast_summary(row)
        detail["accuracy_grade"] = None
        detail["versions"] = _versions_view(row)
        assignment = conn.execute(
            "SELECT rollout_id,cohort,bucket,assigned_at FROM forecast_rollout_assignments WHERE forecast_id=?",
            (forecast_id,),
        ).fetchone()
        detail["rollout"] = dict(assignment) if assignment is not None else None
        detail["snapshot"] = _snapshot_ref(snapshot)
        snapshot_payload = parse_json(snapshot["payload_json"])
        detail["initial_state"] = {
            "state0": snapshot_payload.get("state0"),
            "source": snapshot_payload.get("source"),
        }
        from .adjustments import list_adjustments

        detail["initial_state_adjustments"] = list_adjustments(conn, forecast_id)
        schedule_run = conn.execute(
            """SELECT r.scheduled_for,r.input_offset,r.status AS run_status,
                      s.schedule_mode,s.local_time,s.source_event_id,s.lead_periods,s.next_offset,s.next_due_at,s.state
               FROM schedule_runs r JOIN scheme_schedules s ON s.scheme_id=r.scheme_id
               WHERE r.forecast_id=?""",
            (forecast_id,),
        ).fetchone()
        detail["schedule"] = None if schedule_run is None else {
            "scheduled_for": schedule_run["scheduled_for"], "input_offset": int(schedule_run["input_offset"]),
            "schedule_mode": schedule_run["schedule_mode"], "local_time": schedule_run["local_time"],
            "source_event_id": schedule_run["source_event_id"], "lead_periods": int(schedule_run["lead_periods"]),
            "next_offset": int(schedule_run["next_offset"]), "next_due_at": schedule_run["next_due_at"],
            "state": schedule_run["state"],
        }
        if row["task_status"] == "succeeded":
            point_rows = conn.execute(
                "SELECT * FROM forecast_points WHERE forecast_id=? ORDER BY period_index", (forecast_id,)
            ).fetchall()
            metric_row = conn.execute("SELECT * FROM forecast_metrics WHERE forecast_id=?", (forecast_id,)).fetchone()
            if metric_row is None or len(point_rows) == 0:
                # 防御：事务保证成功状态必与完整结果一并提交。
                raise ApiError(500, "INTERNAL_ERROR", "预报结果不完整")
            detail["points"] = [_point_view(point) for point in point_rows]
            detail["metrics"] = _metrics_view(metric_row)
            dc_value = metric_row["dc"]
            if dc_value is not None and math.isfinite(float(dc_value)):
                thresholds = accuracy_grade_thresholds or (0.90, 0.70, 0.50)
                detail["accuracy_grade"] = accuracy_grade(float(dc_value), thresholds)
            detail["state_end"] = parse_json(row["state_end_json"])
    return detail


def export_forecast_csv(db_path: str, forecast_id: str) -> tuple[str, str]:
    """导出成功任务的逐时段结果表；值与 /forecasts/{id} 的点数组逐项一致。"""
    with closing(connect(db_path)) as conn:
        row = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        if row is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
        if row["task_status"] != "succeeded":
            raise ApiError(409, "STATE_CONFLICT", "只有执行成功的预报才能导出", {"current_status": row["task_status"]})
        point_rows = conn.execute(
            "SELECT * FROM forecast_points WHERE forecast_id=? ORDER BY period_index", (forecast_id,)
        ).fetchall()
    columns = [
        "period_index", "timestamp", "rain_mm", "evap_mm", "observed_q_m3s", "sim_q_m3s", "q_in_m3s",
        "qs_m3s", "qi_m3s", "qg_m3s", "r_mm", "e_mm", "w_mm", "s_mm",
    ]
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(columns)
    for point in point_rows:
        writer.writerow([point[column] if point[column] is not None else "" for column in columns])
    return output.getvalue(), f"forecast-{forecast_id}.csv"


# ---------------------------------------------------------------------------
# 复盘对比与误差分析（全部只读，不产生审计写入、不修改冻结结果）
# ---------------------------------------------------------------------------

def _forecast_row(conn: Any, forecast_id: str) -> Any:
    row = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
    if row is None:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
    return row


def _require_succeeded_result(conn: Any, row: Any, action: str) -> tuple[list[Any], Any]:
    if row["task_status"] != "succeeded":
        raise ApiError(
            409, "STATE_CONFLICT", f"只有执行成功的预报才能{action}",
            {"reason": "forecast_not_succeeded", "forecast_id": row["forecast_id"], "current_status": row["task_status"]},
        )
    point_rows = conn.execute(
        "SELECT * FROM forecast_points WHERE forecast_id=? ORDER BY period_index", (row["forecast_id"],)
    ).fetchall()
    metric_row = conn.execute("SELECT * FROM forecast_metrics WHERE forecast_id=?", (row["forecast_id"],)).fetchone()
    if metric_row is None or len(point_rows) == 0:
        # 防御：事务保证成功状态必与完整结果一并提交。
        raise ApiError(500, "INTERNAL_ERROR", "预报结果不完整")
    return point_rows, metric_row


def _delta(other: float | None, base: float | None) -> float | None:
    """other - base，保留 6 位小数；任一侧缺测时差值无定义（null）。"""
    if other is None or base is None:
        return None
    value = round(other - base, 6)
    return 0.0 if value == 0 else value


def _comparison_side(conn: Any, row: Any, points: list[Any], metrics_row: Any) -> dict[str, Any]:
    scheme_row = conn.execute("SELECT name FROM schemes WHERE scheme_id=?", (row["scheme_id"],)).fetchone()
    snapshot = conn.execute("SELECT * FROM input_snapshots WHERE snapshot_id=?", (row["snapshot_id"],)).fetchone()
    return {
        "forecast_id": row["forecast_id"],
        "scheme_id": row["scheme_id"],
        "scheme_name": scheme_row["name"] if scheme_row is not None else None,
        "scheme_revision": int(row["scheme_revision"]),
        "forecast_kind": row["forecast_kind"],
        "publish_status": row["publish_status"],
        "created_at": row["created_at"],
        "finished_at": row["finished_at"],
        "versions": _versions_view(row),
        "snapshot": _snapshot_ref(snapshot),
        "metrics": _metrics_view(metrics_row),
        "state_end": parse_json(row["state_end_json"]),
    }


def compare_forecasts(db_path: str, forecast_id: str, other_forecast_id: str) -> dict[str, Any]:
    """对比两条成功预报的模拟过程线与指标。

    ``base`` 为路径中的 forecast_id，``other`` 为 other_forecast_id；逐时段差值
    与指标差值统一为 ``other - base``，保留 6 位小数。仅当两条预报共享相同时段
    网格与相同实测基线（同一冻结快照观测）时才可对比，否则返回 409 并说明原因。
    """
    with closing(connect(db_path)) as conn:
        base_row = _forecast_row(conn, forecast_id)
        if other_forecast_id == forecast_id:
            raise ApiError(409, "STATE_CONFLICT", "不能将预报与自身比较", {"reason": "same_forecast", "forecast_id": forecast_id})
        base_points, base_metrics = _require_succeeded_result(conn, base_row, "对比")
        other_row = _forecast_row(conn, other_forecast_id)
        other_points, other_metrics = _require_succeeded_result(conn, other_row, "对比")
        if len(base_points) != len(other_points) or any(
            a["timestamp"] != b["timestamp"] for a, b in zip(base_points, other_points)
        ):
            raise ApiError(
                409, "STATE_CONFLICT", "两条预报的时段序列不一致，无法对比",
                {"reason": "timeline_mismatch", "base_periods": len(base_points), "other_periods": len(other_points)},
            )
        if any(a["observed_q_m3s"] != b["observed_q_m3s"] for a, b in zip(base_points, other_points)):
            raise ApiError(
                409, "STATE_CONFLICT", "两条预报的观测基线不一致，无法对比",
                {"reason": "observed_baseline_mismatch", "base_periods": len(base_points), "other_periods": len(other_points)},
            )
        base = _comparison_side(conn, base_row, base_points, base_metrics)
        other = _comparison_side(conn, other_row, other_points, other_metrics)
    comparison_points = [
        {
            "period_index": int(a["period_index"]),
            "timestamp": a["timestamp"],
            "observed_q_m3s": a["observed_q_m3s"],
            "base_sim_q_m3s": a["sim_q_m3s"],
            "other_sim_q_m3s": b["sim_q_m3s"],
            "delta_q_m3s": _delta(b["sim_q_m3s"], a["sim_q_m3s"]),
        }
        for a, b in zip(base_points, other_points)
    ]
    deltas = {key: _delta(other_metrics[key], base_metrics[key]) for key in METRIC_KEYS}
    return {"base": base, "other": other, "points": comparison_points, "deltas": deltas}


def export_forecast_error_analysis_csv(db_path: str, forecast_id: str) -> tuple[str, str]:
    """导出成功预报的误差分析 CSV。

    第一段为逐时段误差表：error = 模拟 - 实测，abs_error = |error|，
    relative_error_pct = error / 实测 × 100；实测缺测时三列留空，不用模拟值填充。
    空行后的第二段为 metric,value 汇总，列出与详情 metrics 完全一致的指标与
    na_reason；全部指标缺测时数值列留空。UTF-8 BOM、CRLF、RFC 4180 由路由层与 csv 保证。
    """
    with closing(connect(db_path)) as conn:
        row = _forecast_row(conn, forecast_id)
        point_rows, metric_row = _require_succeeded_result(conn, row, "导出误差分析")
    columns = [
        "period_index", "timestamp", "observed_q_m3s", "sim_q_m3s",
        "error_q_m3s", "abs_error_q_m3s", "relative_error_pct",
    ]
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(columns)
    for point in point_rows:
        observed = point["observed_q_m3s"]
        simulated = point["sim_q_m3s"]
        if observed is None or simulated is None:
            error = abs_error = relative = None
        else:
            raw_error = simulated - observed
            error = 0.0 if raw_error == 0 else round(raw_error, 6)
            abs_error = round(abs(raw_error), 6)
            relative = 0.0 if raw_error == 0 else (round(raw_error / observed * 100, 6) if observed != 0 else None)
        writer.writerow([
            int(point["period_index"]), point["timestamp"], observed, simulated,
            "" if error is None else error, "" if abs_error is None else abs_error,
            "" if relative is None else relative,
        ])
    writer.writerow([])
    writer.writerow(["metric", "value"])
    for key in METRIC_KEYS:
        writer.writerow([key, "" if metric_row[key] is None else metric_row[key]])
    writer.writerow(["na_reason", metric_row["na_reason"] or ""])
    return output.getvalue(), f"forecast-{forecast_id}-error-analysis.csv"


# ---------------------------------------------------------------------------
# 冻结输入快照
# ---------------------------------------------------------------------------

def _require_event(conn: Any, event_id: str) -> Any:
    row = conn.execute("SELECT * FROM events WHERE event_id=?", (event_id,)).fetchone()
    if row is None:
        raise ApiError(409, "STATE_CONFLICT", "所选场次不存在或不可用于预报", {"reason": "event_unavailable", "event_id": event_id})
    return row


def _accepted_batch(conn: Any, event_id: str) -> Any:
    batch = conn.execute(
        """SELECT * FROM data_batches WHERE event_id=? AND status='passed' AND source_name=?
           ORDER BY imported_at DESC, rowid DESC LIMIT 1""",
        (event_id, f"golden/{event_id}.csv"),
    ).fetchone()
    if batch is None:
        raise ApiError(409, "STATE_CONFLICT", "所选场次没有已验收的黄金资料批次", {"reason": "event_data_unavailable", "event_id": event_id})
    blocking = conn.execute(
        "SELECT alert_id FROM qc_alerts WHERE batch_id=? AND severity='P1' AND status='open' ORDER BY alert_id",
        (batch["batch_id"],),
    ).fetchall()
    if blocking:
        raise ApiError(
            409, "STATE_CONFLICT", "所选资料批次存在未澄清的 P1 阻断告警",
            {"reason": "blocking_qc_alerts", "event_id": event_id, "batch_id": batch["batch_id"], "alert_ids": [r["alert_id"] for r in blocking]},
        )
    return batch


def _read_station(conn: Any, batch_id: str, station_code: str, n: int, offset: int = 0) -> list[Any]:
    rows = conn.execute(
        """SELECT row_no,obs_time,value,value_status,qc_status FROM observations
           WHERE batch_id=? AND station_code=? ORDER BY row_no LIMIT ? OFFSET ?""",
        (batch_id, station_code, n, offset),
    ).fetchall()
    return rows


def _build_snapshot(
    conn: Any, event: Any, snapshot_kind: Literal["event", "window"], n_periods: int, actor_user_id: str, now: str,
    *, start_index: int = 0, state0_override: dict[str, float] | None = None, extra_source: dict[str, Any] | None = None,
) -> Any:
    """从已验收 golden 批次构造确定性快照；调度滚动可注入上一成功任务末态。"""
    event_id = event["event_id"]
    total_periods = int(event["n_periods"])
    if n_periods < 1 or start_index < 0 or start_index + n_periods > total_periods:
        raise ApiError(409, "STATE_CONFLICT", "所选时间窗不在已验收资料的可用范围内", {"reason": "window_unavailable", "event_id": event_id})
    batch = _accepted_batch(conn, event_id)
    series: dict[str, list[Any]] = {}
    for role, station_code in STATIONS.items():
        series[role] = _read_station(conn, batch["batch_id"], station_code, n_periods, start_index)
        if len(series[role]) != n_periods:
            raise ApiError(409, "STATE_CONFLICT", "所选场次的已验收资料不完整", {"reason": "incomplete_observations", "event_id": event_id, "station_code": station_code})
    timestamps: list[str] = []
    rain: list[float] = []
    evap: list[float] = []
    observed: list[float] = []
    for index in range(n_periods):
        cells = {role: series[role][index] for role in STATIONS}
        times = {str(cell["obs_time"]) for cell in cells.values()}
        if len(times) != 1:
            raise ApiError(409, "STATE_CONFLICT", "所选场次的已验收资料时段不一致", {"reason": "incomplete_observations", "event_id": event_id})
        timestamp = next(iter(times))
        # 时段必须严格按 6 小时连续，不能以补零或插值冒充观测。
        try:
            instant = parse_instant(timestamp)
        except (ValueError, TypeError):
            raise ApiError(409, "STATE_CONFLICT", "所选场次的时间戳不可解析", {"reason": "incomplete_observations", "event_id": event_id}) from None
        if index == 0:
            first_instant = instant
        elif instant != first_instant + STEP * index:
            raise ApiError(409, "STATE_CONFLICT", "所选场次存在缺测时段，不能构造连续输入快照", {"reason": "incomplete_observations", "event_id": event_id, "period_index": index})
        values: dict[str, float] = {}
        for role, cell in cells.items():
            value = cell["value"]
            if (
                value is None or cell["value_status"] != "observed" or cell["qc_status"] not in ("passed", "warning")
                or not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)) or float(value) < 0
            ):
                raise ApiError(409, "STATE_CONFLICT", "所选场次的已验收资料存在缺测或异常值", {"reason": "incomplete_observations", "event_id": event_id, "period_index": index, "station_code": STATIONS[role]})
            values[role] = float(value)
        timestamps.append(timestamp)
        rain.append(values["rain"])
        evap.append(values["evap"])
        observed.append(values["q"])

    if state0_override is not None:
        state0 = {}
        for key in STATE_KEYS:
            value = state0_override.get(key) if isinstance(state0_override, dict) else None
            if (
                not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(float(value)) or float(value) < 0
            ):
                raise ApiError(409, "STATE_CONFLICT", "调度滚动所需的上一任务末态不完整", {"reason": "rolling_state_unavailable", "event_id": event_id})
            state0[key] = float(value)
    else:
        try:
            from .golden import load_events_index

            golden_index = load_events_index()[event_id]
            state0 = {key: float(golden_index.initial_state[key]) for key in STATE_KEYS}
            if any(not math.isfinite(value) or value < 0 for value in state0.values()):
                raise ValueError("invalid initial state")
        except Exception:
            raise ApiError(409, "STATE_CONFLICT", "所选场次的冻结初始状态不可用", {"reason": "initial_state_unavailable", "event_id": event_id}) from None

    payload = {
        "schema_version": 1,
        "snapshot_kind": snapshot_kind,
        "event_id": event_id,
        "timestamps": timestamps,
        "rain_mm": rain,
        "evap_mm": evap,
        "observed_q_m3s": observed,
        "state0": state0,
        "source": {
            "accepted_batch_id": batch["batch_id"],
            "event_id": event_id,
            "initial_state_source": "data/golden manifest events_index",
            "stations": STATIONS,
        },
    }
    if start_index:
        payload["source"]["start_index"] = start_index
    if extra_source:
        payload["source"].update(extra_source)
    digest = payload_hash(payload)
    existing = conn.execute("SELECT * FROM input_snapshots WHERE payload_sha256=?", (digest,)).fetchone()
    if existing is not None:
        return existing
    snapshot_id = new_id("snap_", 16)
    conn.execute(
        "INSERT INTO input_snapshots(snapshot_id,event_id,snapshot_kind,created_by,created_at,payload_json,payload_sha256) VALUES(?,?,?,?,?,?,?)",
        (snapshot_id, event_id, snapshot_kind, actor_user_id, now, canonical_json(payload), digest),
    )
    return conn.execute("SELECT * FROM input_snapshots WHERE snapshot_id=?", (snapshot_id,)).fetchone()


def _resolve_event_snapshot(conn: Any, event_id: str, actor_user_id: str, now: str) -> Any:
    event = _require_event(conn, event_id)
    return _build_snapshot(conn, event, "event", int(event["n_periods"]), actor_user_id, now)


def _resolve_window_snapshot(conn: Any, start_at: datetime, end_at: datetime, actor_user_id: str, now: str) -> Any:
    if start_at.tzinfo is None or end_at.tzinfo is None:
        raise validation_error("input.start_at", "timezone_required")
    start = start_at.astimezone(timezone.utc)
    end = end_at.astimezone(timezone.utc)
    if end <= start:
        raise validation_error("input.end_at", "must_be_after_start_at", "时间窗的结束时间必须晚于开始时间")
    # 离线资料仅有四场冻结事件，没有实时雨量输入。运行态窗口必须从某个已验收
    # 事件起点开始并落在其终点内（初态才有所依据）；不伪造未来或事件外输入。
    matched: tuple[Any, int] | None = None
    for event in conn.execute("SELECT * FROM events ORDER BY start_time,event_id").fetchall():
        event_start = parse_instant(event["start_time"])
        event_end = parse_instant(event["end_time"])
        if start == event_start and end <= event_end:
            delta = end - start
            if delta % STEP != timedelta(0):
                break
            # end_at 是包含在内的最后一个观测时点：start..end 共 count+1 个
            # 6 小时观测。例如 00:00→06:00 是 2 个时点，不是 1 个。
            count = int(delta // STEP) + 1
            if 1 <= count <= int(event["n_periods"]):
                matched = (event, count)
            break
    if matched is None:
        raise ApiError(
            409, "STATE_CONFLICT", "所选时间窗不在已验收冻结资料的可用范围内",
            {"reason": "window_unavailable", "rule": "start_at 须等于某场次起点，end_at 须为 6 小时的整数倍且不晚于该场次终点"},
        )
    event, count = matched
    return _build_snapshot(conn, event, "window", count, actor_user_id, now)


def _verify_frozen_registry(conn: Any, scheme: Any) -> Any:
    model_row = conn.execute(
        "SELECT * FROM model_versions WHERE name=? AND version=?", (scheme["model_name"], scheme["model_version"])
    ).fetchone()
    param_row = conn.execute(
        "SELECT * FROM param_sets WHERE name=? AND version=?", (scheme["param_set_name"], scheme["param_set_version"])
    ).fetchone()
    if model_row is None or param_row is None:
        raise ApiError(409, "STATE_CONFLICT", "方案引用的模型或参数登记不可用，不能发起预报", {"reason": "registry_unavailable"})
    try:
        import xaj
        from .registry import verify_registered_param_set

        with open(xaj.__file__, "rb") as handle:
            code_sha = hashlib.file_digest(handle, "sha256").hexdigest()
        if code_sha != model_row["code_sha256"]:
            raise ValueError("registry checksum mismatch")
        _, param_row = verify_registered_param_set(
            conn, scheme["param_set_name"], scheme["param_set_version"]
        )
    except Exception:
        raise ApiError(409, "STATE_CONFLICT", "方案引用的模型或参数登记与冻结基线校验不一致", {"reason": "registry_unverified"}) from None
    return param_row


# ---------------------------------------------------------------------------
# 受理与回放
# ---------------------------------------------------------------------------

def create_forecast(
    db_path: str, actor: Actor, payload: dict[str, Any], key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """校验 active 方案与场次/窗口，在单事务内落快照、queued 任务、审计、幂等。"""
    idem_key = validate_idempotency_key(key)
    scheme_id = payload["scheme_id"]
    kind = payload["forecast_kind"]
    priority = payload["priority"]
    selection = payload["input"]
    is_event = "event_id" in selection
    if kind == "historical_replay" and not is_event:
        raise validation_error("input", "historical_replay_requires_event")
    if kind == "operational" and is_event:
        raise validation_error("input", "operational_requires_window")
    normalized: dict[str, Any]
    if is_event:
        normalized = {"event_id": str(selection["event_id"])}
    else:
        try:
            start_at = parse_instant(selection["start_at"])
            end_at = parse_instant(selection["end_at"])
        except (ValueError, TypeError):
            raise validation_error("input", "invalid_datetime") from None
        normalized = {
            "start_at": start_at.isoformat().replace("+00:00", "Z"),
            "end_at": end_at.isoformat().replace("+00:00", "Z"),
        }
    request_sha = payload_hash({
        "scheme_id": scheme_id, "forecast_kind": kind, "priority": priority, "input": normalized,
    })
    scope = "forecast.create"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            scheme = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (scheme_id,)).fetchone()
            if scheme is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的方案不存在")
            if scheme["status"] != "active":
                raise ApiError(409, "STATE_CONFLICT", "方案不是当前生效版本，不能发起新预报", {"current_status": scheme["status"]})
            _verify_frozen_registry(conn, scheme)
            now = now_utc()
            if is_event:
                snapshot = _resolve_event_snapshot(conn, normalized["event_id"], actor.user_id or "", now)
            else:
                snapshot = _resolve_window_snapshot(conn, start_at, end_at, actor.user_id or "", now)
            forecast_id = new_id("fc_", 16)
            from .rollout import resolve_forecast_versions

            versions, assignment = resolve_forecast_versions(conn, scheme, forecast_id, now)
            resolved_param = conn.execute(
                "SELECT yaml_sha256 FROM param_sets WHERE name=? AND version=?",
                (versions["param_set_name"], versions["param_set_version"]),
            ).fetchone()
            if resolved_param is None:
                raise ApiError(
                    409, "STATE_CONFLICT", "方案引用的参数版本登记不可用，不能发起预报",
                    {"reason": "registry_unavailable"},
                )
            rollout_details: dict[str, Any] = {}
            if assignment is not None:
                rollout_details = {
                    "rollout_id": assignment["rollout_id"], "cohort": assignment["cohort"], "bucket": assignment["bucket"],
                }
            audit_id = append_audit(
                conn, actor=actor, action="FORECAST_REQUESTED", entity_type="forecast", entity_id=forecast_id,
                from_state=None, to_state="queued", reason=None,
                details={
                    "scheme_id": scheme_id, "scheme_revision": int(scheme["revision"]),
                    "snapshot_id": snapshot["snapshot_id"], "forecast_kind": kind, "priority": priority,
                    **rollout_details,
                },
                request_id=request_id, occurred_at=now,
            )
            conn.execute(
                """INSERT INTO forecasts(forecast_id,scheme_id,scheme_revision,snapshot_id,forecast_kind,priority,
                        task_status,publish_status,replay_of_forecast_id,requested_by,created_at,started_at,finished_at,
                        attempt_count,duration_ms,error_code,error_message,error_retryable,state_end_json,audit_id,request_id,
                        frozen_model_name,frozen_model_version,frozen_param_set_name,frozen_param_set_version,frozen_yaml_sha256)
                   VALUES(?,?,?,?,?,?, 'queued','draft',NULL,?,?,NULL,NULL,1,NULL,NULL,NULL,NULL,NULL,?,?,?,?,?,?,?)""",
                (
                    forecast_id, scheme_id, int(scheme["revision"]), snapshot["snapshot_id"], kind, priority,
                    actor.user_id, now, audit_id, request_id, versions["model_name"], versions["model_version"],
                    versions["param_set_name"], versions["param_set_version"], resolved_param["yaml_sha256"],
                ),
            )
            if assignment is not None:
                conn.execute(
                    """INSERT INTO forecast_rollout_assignments(forecast_id,rollout_id,cohort,bucket,assigned_at)
                       VALUES(?,?,?,?,?)""",
                    (
                        forecast_id, assignment["rollout_id"], assignment["cohort"],
                        int(assignment["bucket"]), assignment["assigned_at"],
                    ),
                )
            row = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            body = forecast_summary(row)
            headers = {"Location": f"/api/v1/forecasts/{forecast_id}"}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 202, body, headers, now)
            conn.commit()
            return 202, body, headers
        except BaseException:
            conn.rollback()
            raise


def replay_forecast(
    db_path: str, actor: Actor, source_forecast_id: str, key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """从既有预报的冻结快照/版本新建历史回放；绝不改写原任务与原结果。"""
    idem_key = validate_idempotency_key(key)
    request_sha = payload_hash({"source_forecast_id": source_forecast_id})
    scope = f"forecast.replay:{source_forecast_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            source = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (source_forecast_id,)).fetchone()
            if source is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
            snapshot = conn.execute("SELECT * FROM input_snapshots WHERE snapshot_id=?", (source["snapshot_id"],)).fetchone()
            if snapshot is None:
                raise ApiError(409, "STATE_CONFLICT", "原预报没有冻结快照，不能回放", {"reason": "snapshot_unavailable"})
            now = now_utc()
            forecast_id = new_id("fc_", 16)
            audit_id = append_audit(
                conn, actor=actor, action="FORECAST_REPLAYED", entity_type="forecast", entity_id=forecast_id,
                from_state=None, to_state="queued", reason=None,
                details={
                    "replay_of_forecast_id": source_forecast_id, "source_task_status": source["task_status"],
                    "source_forecast_kind": source["forecast_kind"], "snapshot_id": source["snapshot_id"],
                    "scheme_id": source["scheme_id"], "scheme_revision": int(source["scheme_revision"]),
                },
                request_id=request_id, occurred_at=now,
            )
            conn.execute(
                """INSERT INTO forecasts(forecast_id,scheme_id,scheme_revision,snapshot_id,forecast_kind,priority,
                        task_status,publish_status,replay_of_forecast_id,requested_by,created_at,started_at,finished_at,
                        attempt_count,duration_ms,error_code,error_message,error_retryable,state_end_json,audit_id,request_id,
                        frozen_model_name,frozen_model_version,frozen_param_set_name,frozen_param_set_version,frozen_yaml_sha256)
                   VALUES(?,?,?,?, 'historical_replay',?, 'queued','draft',?,?,?,NULL,NULL,1,NULL,NULL,NULL,NULL,NULL,?,?,?,?,?,?,?)""",
                (
                    forecast_id, source["scheme_id"], int(source["scheme_revision"]), source["snapshot_id"],
                    source["priority"], source_forecast_id, actor.user_id, now, audit_id, request_id,
                    source["frozen_model_name"], source["frozen_model_version"], source["frozen_param_set_name"],
                    source["frozen_param_set_version"], source["frozen_yaml_sha256"],
                ),
            )
            row = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            body = forecast_summary(row)
            headers = {"Location": f"/api/v1/forecasts/{forecast_id}"}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 202, body, headers, now)
            conn.commit()
            return 202, body, headers
        except BaseException:
            conn.rollback()
            raise


# ---------------------------------------------------------------------------
# 后台执行器使用的状态迁移（每条边单独事务，审计与状态同提交）
# ---------------------------------------------------------------------------

def claim_next_forecast(db_path: str) -> dict[str, Any] | None:
    """按 urgent 优先、FIFO 原子认领 queued→running。"""
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                """SELECT * FROM forecasts WHERE task_status='queued'
                   ORDER BY CASE priority WHEN 'urgent' THEN 0 ELSE 1 END, created_at, rowid LIMIT 1"""
            ).fetchone()
            if row is None:
                conn.rollback()
                return None
            started = now_utc()
            updated = conn.execute(
                "UPDATE forecasts SET task_status='running', started_at=?, finished_at=NULL, duration_ms=NULL WHERE forecast_id=? AND task_status='queued'",
                (started, row["forecast_id"]),
            )
            if updated.rowcount != 1:
                conn.rollback()
                return None
            claimed = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (row["forecast_id"],)).fetchone()
            conn.commit()
            return dict(claimed)
        except BaseException:
            conn.rollback()
            raise


def _elapsed_ms(started_at: str | None, finished_at: str) -> float:
    if not started_at:
        return 0.0
    try:
        return max(0.0, round((parse_instant(finished_at) - parse_instant(started_at)).total_seconds() * 1000.0, 3))
    except (ValueError, TypeError):
        return 0.0


def record_forecast_attempt(db_path: str, forecast_id: str, attempt: int) -> bool:
    """质量收口阶段可重试失败后、下一次模型调用前记录已进行的尝试次数。

    只允许把 running 任务的 ``attempt_count`` 从较小值推进到 ``attempt``；
    不改状态、不写审计，成功/终失败仍由既有终态事务统一留痕。
    """
    attempt = int(attempt)
    if attempt < 2:
        return False
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            updated = conn.execute(
                "UPDATE forecasts SET attempt_count=? WHERE forecast_id=? AND task_status='running' AND attempt_count<?",
                (attempt, forecast_id, attempt),
            )
            if updated.rowcount != 1:
                conn.rollback()
                return False
            conn.commit()
            return True
        except BaseException:
            conn.rollback()
            raise


def mark_forecast_succeeded(
    db_path: str, forecast_id: str, duration_ms: float, points: list[dict[str, Any]],
    metrics: dict[str, Any], state_end: dict[str, Any],
) -> bool:
    """将 running→succeeded，并在同一事务写入完整 points/metrics/state_end 与审计。"""
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            if row is None or row["task_status"] != "running":
                conn.rollback()
                return False
            finished = now_utc()
            duration = max(0.0, round(float(duration_ms), 3))
            for point in points:
                conn.execute(
                    """INSERT INTO forecast_points(forecast_id,period_index,timestamp,rain_mm,evap_mm,observed_q_m3s,
                            sim_q_m3s,q_in_m3s,qs_m3s,qi_m3s,qg_m3s,r_mm,e_mm,w_mm,s_mm)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        forecast_id, point["period_index"], point["timestamp"], point["rain_mm"], point["evap_mm"],
                        point["observed_q_m3s"], point["sim_q_m3s"], point["q_in_m3s"], point["qs_m3s"], point["qi_m3s"],
                        point["qg_m3s"], point["r_mm"], point["e_mm"], point["w_mm"], point["s_mm"],
                    ),
                )
            conn.execute(
                """INSERT INTO forecast_metrics(forecast_id,dc,rmse,kge,peak_obs_m3s,peak_sim_m3s,peak_err_pct,
                        peak_time_err_h,runoff_depth_obs_mm,runoff_depth_sim_mm,runoff_depth_err_pct,na_reason)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (forecast_id, *[metrics[key] for key in METRIC_KEYS], metrics["na_reason"]),
            )
            updated = conn.execute(
                """UPDATE forecasts SET task_status='succeeded', finished_at=?, duration_ms=?, state_end_json=?,
                          error_code=NULL,error_message=NULL,error_retryable=NULL
                   WHERE forecast_id=? AND task_status='running'""",
                (finished, duration, canonical_json(state_end), forecast_id),
            )
            if updated.rowcount != 1:
                conn.rollback()
                return False
            append_audit(
                conn, actor=SYSTEM_ACTOR, action="FORECAST_SUCCEEDED", entity_type="forecast", entity_id=forecast_id,
                from_state="running", to_state="succeeded", reason=None,
                details={
                    "duration_ms": duration, "n_points": len(points), "dc": metrics.get("dc"),
                    "rmse": metrics.get("rmse"), "na_reason": metrics.get("na_reason"),
                    "attempts": int(row["attempt_count"]),
                },
                request_id=row["request_id"], occurred_at=finished,
            )
            # O2：超警自动判别与告警入箱，与成功结果/审计同一事务提交。
            from .warnings import evaluate_forecast_warnings

            snapshot = conn.execute(
                "SELECT event_id FROM input_snapshots WHERE snapshot_id=?", (row["snapshot_id"],)
            ).fetchone()
            evaluate_forecast_warnings(
                conn, forecast_id=forecast_id,
                event_id=snapshot["event_id"] if snapshot is not None else None,
                timestamps=[str(point["timestamp"]) for point in points],
                values=[point["sim_q_m3s"] for point in points],
                detected_at=finished,
            )
            conn.commit()
            return True
        except BaseException:
            conn.rollback()
            raise


def mark_forecast_failed(
    db_path: str, forecast_id: str, code: str, message: str, retryable: bool, duration_ms: float,
) -> bool:
    """将 running→failed，只落白名单内的脱敏错误，不写任何结果表。"""
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            if row is None or row["task_status"] != "running":
                conn.rollback()
                return False
            finished = now_utc()
            duration = max(0.0, round(float(duration_ms), 3))
            updated = conn.execute(
                """UPDATE forecasts SET task_status='failed', finished_at=?, duration_ms=?,
                          error_code=?, error_message=?, error_retryable=?, state_end_json=NULL
                   WHERE forecast_id=? AND task_status='running'""",
                (finished, duration, code, message, int(bool(retryable)), forecast_id),
            )
            if updated.rowcount != 1:
                conn.rollback()
                return False
            from .notifications import enqueue_forecast_failed_notification

            enqueue_forecast_failed_notification(
                conn, forecast_id, row["scheme_id"], code, message, bool(retryable),
                int(row["attempt_count"]), duration, finished,
            )
            append_audit(
                conn, actor=SYSTEM_ACTOR, action="FORECAST_FAILED", entity_type="forecast", entity_id=forecast_id,
                from_state="running", to_state="failed", reason=code,
                details={
                    "error_code": code, "retryable": bool(retryable), "duration_ms": duration,
                    "attempts": int(row["attempt_count"]),
                },
                request_id=row["request_id"], occurred_at=finished,
            )
            conn.commit()
            return True
        except BaseException:
            conn.rollback()
            raise


def recover_interrupted_forecasts(db_path: str) -> int:
    """启动恢复：上次进程遗留的 running 任务不能被静默当作成功或回退 queued。"""
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT forecast_id,started_at FROM forecasts WHERE task_status='running' ORDER BY created_at").fetchall()
    count = 0
    for row in rows:
        duration = _elapsed_ms(row["started_at"], now_utc())
        if mark_forecast_failed(
            db_path, row["forecast_id"], "WORKER_INTERRUPTED", "后台执行器中断导致预报未完成，请重新发起或回放", True, duration
        ):
            count += 1
    return count

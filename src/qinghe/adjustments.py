"""二期补强：值班长在任务受理后、模型认领前校正初始状态。

原始快照不修改、不删除；每次校正在一个事务内生成新快照、替换 queued 任务的
快照引用并记录版本、操作者、原因、前后值及审计。任务一旦 running，输入已交给
模型，不再允许改动，只能失败后重新发起/回放。
"""
from __future__ import annotations

import copy
from contextlib import closing
from typing import Any

from .errors import ApiError
from .forecasting import STATE_KEYS
from .governance import (
    Actor, append_audit, new_id, payload_hash, read_idempotent, save_idempotent,
    validate_idempotency_key, validation_error,
)
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json


def _normalise_state(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict) or set(raw) != set(STATE_KEYS):
        raise validation_error("state0", "exact_state_keys_required", "state0 必须且只能包含 WU/WL/WD/S/QS/QI/QG")
    result: dict[str, float] = {}
    for key in STATE_KEYS:
        value = raw[key]
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value != value or value in (float("inf"), float("-inf")):
            raise validation_error("state0." + key, "finite_number_required")
        if value < 0:
            raise validation_error("state0." + key, "must_be_nonnegative")
        result[key] = float(value)
    return result


def adjustment_view(row: Any) -> dict[str, Any]:
    return {
        "adjustment_id": row["adjustment_id"], "forecast_id": row["forecast_id"], "version": int(row["version"]),
        "previous_snapshot_id": row["previous_snapshot_id"], "new_snapshot_id": row["new_snapshot_id"],
        "before": parse_json(row["before_json"]), "after": parse_json(row["after_json"]),
        "reason": row["reason"], "approved_by": row["approved_by"], "approved_role": row["approved_role"],
        "adjusted_at": row["adjusted_at"], "request_id": row["request_id"],
    }


def list_adjustments(conn: Any, forecast_id: str) -> list[dict[str, Any]]:
    return [adjustment_view(row) for row in conn.execute(
        "SELECT * FROM initial_state_adjustments WHERE forecast_id=? ORDER BY version", (forecast_id,)
    ).fetchall()]


def adjust_initial_state(
    db_path: str, actor: Actor, forecast_id: str, raw_state: Any, reason: str, key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    if actor.role != "chief":
        raise ApiError(403, "ROLE_NOT_ALLOWED", "只有值班长可以复核校正初始状态")
    idem_key = validate_idempotency_key(key)
    state0 = _normalise_state(raw_state)
    cleaned_reason = str(reason).strip()
    if not 2 <= len(cleaned_reason) <= 500:
        raise validation_error("reason", "length_or_blank", "原因去除首尾空白后须为 2–500 个字符")
    request_sha = payload_hash({"forecast_id": forecast_id, "state0": state0, "reason": cleaned_reason})
    scope = f"forecast.initial_state:{forecast_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
            if cached is not None:
                conn.rollback()
                return cached
            forecast = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            if forecast is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
            if forecast["task_status"] != "queued":
                raise ApiError(409, "STATE_CONFLICT", "只有尚未被模型认领的 queued 预报可以校正初始状态", {
                    "reason": "initial_state_not_adjustable", "task_status": forecast["task_status"],
                })
            snapshot = conn.execute("SELECT * FROM input_snapshots WHERE snapshot_id=?", (forecast["snapshot_id"],)).fetchone()
            payload = parse_json(snapshot["payload_json"])
            before = _normalise_state(payload.get("state0"))
            if state0 == before:
                raise validation_error("state0", "unchanged", "校正后的初始状态与当前值相同")
            version = int(conn.execute(
                "SELECT COALESCE(MAX(version),0) FROM initial_state_adjustments WHERE forecast_id=?", (forecast_id,)
            ).fetchone()[0]) + 1
            now = now_utc()
            adjustment_id = new_id("isa_", 16)
            new_payload = copy.deepcopy(payload)
            new_payload["state0"] = state0
            new_payload["source"]["initial_state_source"] = "manual_chief_adjustment"
            new_payload["source"]["manual_adjustment"] = {
                "adjustment_id": adjustment_id, "version": version, "forecast_id": forecast_id,
                "approved_by": actor.user_id, "approved_role": actor.role, "approved_at": now,
                "reason": cleaned_reason, "previous_snapshot_id": snapshot["snapshot_id"],
            }
            digest = payload_hash(new_payload)
            existing = conn.execute("SELECT * FROM input_snapshots WHERE payload_sha256=?", (digest,)).fetchone()
            if existing is not None:
                new_snapshot_id = existing["snapshot_id"]
            else:
                new_snapshot_id = new_id("snap_", 16)
                conn.execute(
                    """INSERT INTO input_snapshots(snapshot_id,event_id,snapshot_kind,created_by,created_at,payload_json,payload_sha256)
                       VALUES(?,?,?,?,?,?,?)""",
                    (new_snapshot_id, snapshot["event_id"], snapshot["snapshot_kind"], actor.user_id, now,
                     canonical_json(new_payload), digest),
                )
            changed = conn.execute(
                "UPDATE forecasts SET snapshot_id=? WHERE forecast_id=? AND task_status='queued'",
                (new_snapshot_id, forecast_id),
            )
            if changed.rowcount != 1:
                raise ApiError(409, "STATE_CONFLICT", "预报状态已改变，请重新读取")
            audit_id = append_audit(
                conn, actor=actor, action="FORECAST_INITIAL_STATE_ADJUSTED", entity_type="forecast", entity_id=forecast_id,
                from_state="queued", to_state="queued", reason=cleaned_reason,
                details={
                    "adjustment_id": adjustment_id, "version": version, "approved_by": actor.user_id,
                    "approved_role": actor.role, "previous_snapshot_id": snapshot["snapshot_id"],
                    "new_snapshot_id": new_snapshot_id, "before": before, "after": state0,
                },
                request_id=request_id, occurred_at=now,
            )
            conn.execute(
                """INSERT INTO initial_state_adjustments(adjustment_id,forecast_id,version,previous_snapshot_id,new_snapshot_id,
                       before_json,after_json,reason,approved_by,approved_role,adjusted_at,request_id)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (adjustment_id, forecast_id, version, snapshot["snapshot_id"], new_snapshot_id, canonical_json(before),
                 canonical_json(state0), cleaned_reason, actor.user_id, actor.role, now, request_id),
            )
            body = {
                "forecast_id": forecast_id, "adjustment_id": adjustment_id, "version": version,
                "previous_snapshot_id": snapshot["snapshot_id"], "snapshot_id": new_snapshot_id,
                "before": before, "state0": state0, "reason": cleaned_reason,
                "approved_by": actor.user_id, "approved_role": actor.role, "adjusted_at": now,
                "audit_id": audit_id, "request_id": request_id,
            }
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, {}, now)
            conn.commit()
            return 200, body, {}
        except BaseException:
            conn.rollback()
            raise

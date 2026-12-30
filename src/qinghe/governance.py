"""方案治理、幂等与只追加审计（核心业务贯通阶段，C1/C6）。

设计约束：
- 所有写路径在单个 SQLite ``BEGIN IMMEDIATE`` 事务中完成业务变更、审计和幂等记录；
  任一步失败整体回滚，不会留下“状态已变但无审计”的路径。
- ``audit_logs`` 只追加，并以 canonical JSON 的 SHA-256 串成哈希链；
  ``prev_hash`` 指向上一条（按 seq）的 ``entry_hash``，首条为 null。
- 幂等键按 (操作者, 操作范围, 键) 唯一；同键同载荷返回首次已提交响应，
  同键不同载荷返回 409 IDEMPOTENCY_KEY_REUSED。授权检查在进入本模块前完成。
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from contextlib import closing
from dataclasses import dataclass
from typing import Any, Literal
from uuid import uuid4

from .errors import ApiError
from .registry import verify_registered_param_set
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json

ROLES = ("forecaster", "chief", "admin", "inspector")
SCHEDULE_MODES = ("manual", "daily", "flood_season", "custom")
AUDIT_ACTIONS = (
    "SCHEME_CREATED", "SCHEME_ACTIVATED", "SCHEME_DEACTIVATED", "SCHEME_ROLLED_BACK", "SCHEME_DELETED",
    "PARAM_SET_REGISTERED", "ROLLOUT_STARTED", "ROLLOUT_PERCENT_CHANGED", "ROLLOUT_PROMOTED", "ROLLOUT_ROLLED_BACK",
    "FORECAST_REQUESTED", "FORECAST_SUCCEEDED", "FORECAST_FAILED", "FORECAST_REPLAYED",
    "FORECAST_INITIAL_STATE_ADJUSTED",
    "FORECAST_RETURNED", "PRODUCT_ISSUED", "PRODUCT_CORRECTION_ISSUED", "QC_ALERT_ACKNOWLEDGED",
    "FLOOD_WARNING_ACKNOWLEDGED",
)
IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
LOCAL_TIME_PATTERN = re.compile(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


@dataclass(frozen=True)
class Actor:
    """审计主体。系统执行器的 user_id/role 为空或 system。"""

    user_id: str | None
    label: str
    role: str | None

    @classmethod
    def from_user(cls, user: Any) -> "Actor":
        return cls(user.user_id, str(user.user["username"]), str(user.role))


SYSTEM_ACTOR = Actor(None, "系统执行器", "system")


def new_id(prefix: str, length: int = 16) -> str:
    return prefix + uuid4().hex[:length]


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def payload_hash(payload: Any) -> str:
    return sha256_hex(canonical_json(payload))


def validation_error(field: str, reason: str, message: str = "请求字段校验失败") -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, {"issues": [{"field": field, "reason": reason}]})


def validate_idempotency_key(value: str | None) -> str:
    if value is None:
        raise validation_error("Idempotency-Key", "missing")
    if not IDEMPOTENCY_PATTERN.fullmatch(value):
        raise validation_error("Idempotency-Key", "invalid_format")
    return value


def _validate_schedule(conn: Any, mode: str, raw: Any) -> dict[str, Any] | None:
    """校验随方案登记的调度定义；手工方案不得夹带隐性自动规则。"""
    if mode == "manual":
        if raw is not None:
            raise validation_error("schedule", "schedule_not_allowed_for_manual")
        return None
    if mode not in ("daily", "flood_season"):
        raise validation_error("schedule_mode", "only_manual_daily_flood_season_supported", "仅支持 manual、daily、flood_season 调度")
    if not isinstance(raw, dict):
        raise validation_error("schedule", "required_for_scheduled_mode", "自动调度方案必须提供 schedule")
    local_time = str(raw.get("local_time", ""))
    if not LOCAL_TIME_PATTERN.fullmatch(local_time):
        raise validation_error("schedule.local_time", "invalid_local_time", "本地时刻须为 HH:MM（24 小时制）")
    source_event_id = str(raw.get("source_event_id", ""))
    event = conn.execute("SELECT * FROM events WHERE event_id=?", (source_event_id,)).fetchone()
    if event is None:
        raise validation_error("schedule.source_event_id", "unknown_event", "调度输入的来源场次未登记")
    lead = raw.get("lead_periods")
    if not isinstance(lead, int) or isinstance(lead, bool) or not 1 <= lead <= int(event["n_periods"]):
        raise validation_error("schedule.lead_periods", "out_of_range", "每次预报时段数须为来源场次范围内的整数")
    flood_start = raw.get("flood_start")
    flood_end = raw.get("flood_end")
    if mode == "daily":
        if flood_start is not None or flood_end is not None:
            raise validation_error("schedule", "flood_window_not_allowed_for_daily")
    else:
        if not isinstance(flood_start, str) or not isinstance(flood_end, str):
            raise validation_error("schedule", "flood_window_required")
        try:
            start = date.fromisoformat(f"2000-{flood_start}")
            end = date.fromisoformat(f"2000-{flood_end}")
            if flood_start != start.strftime("%m-%d") or flood_end != end.strftime("%m-%d") or end <= start:
                raise ValueError("invalid window")
        except ValueError:
            raise validation_error("schedule", "invalid_flood_window", "汛期须为 MM-DD 且起止均在同一年内、结束晚于开始") from None
    return {
        "local_time": local_time,
        "flood_start": flood_start,
        "flood_end": flood_end,
        "source_event_id": source_event_id,
        "lead_periods": lead,
    }


def scheme_schedule_view(row: Any) -> dict[str, Any]:
    return {
        "scheme_id": row["scheme_id"],
        "schedule_mode": row["schedule_mode"],
        "local_time": row["local_time"],
        "timezone": "Asia/Shanghai",
        "flood_start": row["flood_start"],
        "flood_end": row["flood_end"],
        "source_event_id": row["source_event_id"],
        "lead_periods": int(row["lead_periods"]),
        "next_offset": int(row["next_offset"]),
        "next_due_at": row["next_due_at"],
        "state": row["state"],
        "terminal_reason": row["terminal_reason"],
    }


# ---------------------------------------------------------------------------
# 审计
# ---------------------------------------------------------------------------

def append_audit(
    conn: Any,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: str,
    from_state: str | None,
    to_state: str | None,
    reason: str | None,
    details: dict[str, Any] | None,
    request_id: str,
    occurred_at: str | None = None,
) -> str:
    """在调用方事务内追加一条审计并返回 audit_id（不自行 commit）。"""
    if action not in AUDIT_ACTIONS:
        raise ValueError(f"unknown audit action: {action}")
    last = conn.execute("SELECT entry_hash FROM audit_logs ORDER BY seq DESC LIMIT 1").fetchone()
    prev_hash = last["entry_hash"] if last is not None else None
    audit_id = new_id("aud_", 16)
    occurred = occurred_at or now_utc()
    record = {
        "audit_id": audit_id,
        "occurred_at": occurred,
        "actor_user_id": actor.user_id,
        "actor_label": actor.label,
        "actor_role": actor.role,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "from_state": from_state,
        "to_state": to_state,
        "reason": reason,
        "details": details,
        "request_id": request_id,
        "prev_hash": prev_hash,
    }
    entry_hash = payload_hash(record)
    conn.execute(
        """INSERT INTO audit_logs(audit_id,occurred_at,actor_user_id,actor_label,actor_role,action,
                entity_type,entity_id,from_state,to_state,reason,details_json,request_id,prev_hash,entry_hash)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            audit_id, occurred, actor.user_id, actor.label, actor.role, action, entity_type, entity_id,
            from_state, to_state, reason, None if details is None else canonical_json(details), request_id,
            prev_hash, entry_hash,
        ),
    )
    return audit_id


def audit_view(row: Any) -> dict[str, Any]:
    return {
        "audit_id": row["audit_id"],
        "occurred_at": row["occurred_at"],
        "actor_user_id": row["actor_user_id"],
        "actor_label": row["actor_label"],
        "actor_role": row["actor_role"],
        "action": row["action"],
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "from_state": row["from_state"],
        "to_state": row["to_state"],
        "reason": row["reason"],
        "details": parse_json(row["details_json"]),
        "request_id": row["request_id"],
        "prev_hash": row["prev_hash"],
        "entry_hash": row["entry_hash"],
    }


def verify_audit_chain(conn: Any) -> dict[str, Any]:
    """重算整条哈希链，返回校验结果（用于测试、启动自检和证据脚本）。"""
    rows = conn.execute("SELECT * FROM audit_logs ORDER BY seq").fetchall()
    previous: str | None = None
    for index, row in enumerate(rows):
        record = {
            "audit_id": row["audit_id"],
            "occurred_at": row["occurred_at"],
            "actor_user_id": row["actor_user_id"],
            "actor_label": row["actor_label"],
            "actor_role": row["actor_role"],
            "action": row["action"],
            "entity_type": row["entity_type"],
            "entity_id": row["entity_id"],
            "from_state": row["from_state"],
            "to_state": row["to_state"],
            "reason": row["reason"],
            "details": parse_json(row["details_json"]),
            "request_id": row["request_id"],
            "prev_hash": previous,
        }
        expected = payload_hash(record)
        if row["prev_hash"] != previous or row["entry_hash"] != expected:
            return {"ok": False, "entries": len(rows), "broken_at": row["audit_id"], "broken_seq": row["seq"]}
        previous = expected
    return {"ok": True, "entries": len(rows), "head_hash": previous}


# ---------------------------------------------------------------------------
# 幂等
# ---------------------------------------------------------------------------

def read_idempotent(
    conn: Any, actor_user_id: str, scope: str, key: str, request_sha256: str
) -> tuple[int, dict[str, Any], dict[str, str]] | None:
    row = conn.execute(
        "SELECT * FROM idempotency_keys WHERE actor_user_id=? AND scope=? AND idem_key=?",
        (actor_user_id, scope, key),
    ).fetchone()
    if row is None:
        return None
    if row["request_sha256"] != request_sha256:
        raise ApiError(409, "IDEMPOTENCY_KEY_REUSED", "相同幂等键对应的请求载荷不同")
    return int(row["status_code"]), parse_json(row["response_json"]), parse_json(row["headers_json"]) or {}


def save_idempotent(
    conn: Any,
    actor_user_id: str,
    scope: str,
    key: str,
    request_sha256: str,
    status_code: int,
    response: dict[str, Any],
    headers: dict[str, str],
    created_at: str,
) -> None:
    conn.execute(
        """INSERT INTO idempotency_keys(actor_user_id,scope,idem_key,request_sha256,status_code,
                response_json,headers_json,created_at) VALUES(?,?,?,?,?,?,?,?)""",
        (
            actor_user_id, scope, key, request_sha256, status_code, canonical_json(response),
            canonical_json(headers), created_at,
        ),
    )


# ---------------------------------------------------------------------------
# 方案
# ---------------------------------------------------------------------------

def scheme_view(row: Any) -> dict[str, Any]:
    """Scheme 公开字段；严格不含参数数值和内部冻结列。"""
    return {
        "scheme_id": row["scheme_id"],
        "basin_id": row["basin_id"],
        "name": row["name"],
        "model_name": row["model_name"],
        "model_version": row["model_version"],
        "param_set_name": row["param_set_name"],
        "param_set_version": row["param_set_version"],
        "schedule_mode": row["schedule_mode"],
        "status": row["status"],
        "revision": int(row["revision"]),
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "first_activated_at": row["first_activated_at"],
        "deactivated_at": row["deactivated_at"],
    }


def _record_scheme_revision(conn: Any, scheme_id: str, source_action: str, recorded_at: str) -> None:
    row = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (scheme_id,)).fetchone()
    if row is None:
        raise RuntimeError("scheme disappeared while recording revision")
    conn.execute(
        "INSERT INTO scheme_revisions(scheme_id,revision,status,snapshot_json,recorded_at,source_action) VALUES(?,?,?,?,?,?)",
        (scheme_id, int(row["revision"]), row["status"], canonical_json(scheme_view(row)), recorded_at, source_action),
    )


def list_schemes(db_path: str, *, scheme_id: str | None = None) -> list[dict[str, Any]]:
    with closing(connect(db_path)) as conn:
        if scheme_id is not None:
            rows = conn.execute(
                """SELECT s.* FROM schemes s WHERE s.scheme_id=?
                   AND NOT EXISTS (SELECT 1 FROM scheme_deletions d WHERE d.scheme_id=s.scheme_id)""",
                (scheme_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT s.* FROM schemes s
                   WHERE NOT EXISTS (SELECT 1 FROM scheme_deletions d WHERE d.scheme_id=s.scheme_id)
                   ORDER BY s.created_at DESC, s.rowid DESC"""
            ).fetchall()
    return [scheme_view(row) for row in rows]


def create_scheme(
    db_path: str, actor: Actor, payload: dict[str, Any], key: str | None, request_id: str
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """登记草稿方案：仅引用已登记且校验一致的模型/参数版本；无生效副作用。"""
    idem_key = validate_idempotency_key(key)
    request_sha = payload_hash(payload)
    scope = "scheme.create"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            # 业务校验（契约允许字段之外的语义约束）。
            if payload["basin_id"] != "qinghe":
                raise validation_error("basin_id", "unsupported_basin", "本期仅登记青河流域（qinghe）方案")
            if not str(payload["name"]).strip():
                raise validation_error("name", "blank")
            schedule = _validate_schedule(conn, payload["schedule_mode"], payload.get("schedule"))
            model_row = conn.execute(
                "SELECT name,version FROM model_versions WHERE name=? AND version=?",
                (payload["model_name"], payload["model_version"]),
            ).fetchone()
            if model_row is None:
                raise validation_error("model_version", "unknown_model_version", "引用的模型版本未登记")
            try:
                verify_registered_param_set(
                    conn, payload["param_set_name"], payload["param_set_version"]
                )
            except ValueError:
                # 区分“未登记”与“登记后内容校验失败”的既有错误边界。
                exists = conn.execute(
                    "SELECT 1 FROM param_sets WHERE name=? AND version=?",
                    (payload["param_set_name"], payload["param_set_version"]),
                ).fetchone()
                if exists is None:
                    raise validation_error("param_set_version", "unknown_param_set_version", "引用的参数集版本未登记") from None
                raise validation_error("param_set_name", "parameter_registry_unverified", "参数登记与冻结文件校验不一致") from None
            now = now_utc()
            scheme_id = new_id("sch_", 12)
            conn.execute(
                """INSERT INTO schemes(scheme_id,basin_id,name,model_name,model_version,param_set_name,
                        param_set_version,schedule_mode,status,revision,created_by,created_at,
                        first_activated_at,deactivated_at) VALUES(?,?,?,?,?,?,?,?, 'draft',1,?,?,NULL,NULL)""",
                (
                    scheme_id, payload["basin_id"], payload["name"], payload["model_name"], payload["model_version"],
                    payload["param_set_name"], payload["param_set_version"], payload["schedule_mode"], actor.user_id, now,
                ),
            )
            if schedule is not None:
                conn.execute(
                    """INSERT INTO scheme_schedules(scheme_id,schedule_mode,local_time,flood_start,flood_end,
                           source_event_id,lead_periods,next_offset,next_due_at,state,terminal_reason,created_by,created_at)
                       VALUES(?,?,?,?,?,?,?,0,NULL,'waiting',NULL,?,?)""",
                    (
                        scheme_id, payload["schedule_mode"], schedule["local_time"], schedule["flood_start"],
                        schedule["flood_end"], schedule["source_event_id"], schedule["lead_periods"],
                        actor.user_id, now,
                    ),
                )
            append_audit(
                conn, actor=actor, action="SCHEME_CREATED", entity_type="scheme", entity_id=scheme_id,
                from_state=None, to_state="draft", reason=None,
                details={
                    "basin_id": payload["basin_id"], "name": payload["name"], "model_name": payload["model_name"],
                    "model_version": payload["model_version"], "param_set_name": payload["param_set_name"],
                    "param_set_version": payload["param_set_version"], "schedule_mode": payload["schedule_mode"],
                },
                request_id=request_id, occurred_at=now,
            )
            _record_scheme_revision(conn, scheme_id, "SCHEME_CREATED", now)
            row = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (scheme_id,)).fetchone()
            body = scheme_view(row)
            headers = {"Location": f"/api/v1/schemes/{scheme_id}"}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 201, body, headers, now)
            conn.commit()
            return 201, body, headers
        except BaseException:
            conn.rollback()
            raise


def get_scheme_schedule(db_path: str, scheme_id: str) -> dict[str, Any]:
    """读取非手工方案的调度定义与持久化游标。"""
    with closing(connect(db_path)) as conn:
        scheme = conn.execute(
            """SELECT s.scheme_id,s.schedule_mode FROM schemes s WHERE s.scheme_id=?
               AND NOT EXISTS (SELECT 1 FROM scheme_deletions d WHERE d.scheme_id=s.scheme_id)""",
            (scheme_id,),
        ).fetchone()
        if scheme is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的方案不存在")
        row = conn.execute("SELECT * FROM scheme_schedules WHERE scheme_id=?", (scheme_id,)).fetchone()
    if row is None:
        return {"scheme_id": scheme_id, "schedule_mode": scheme["schedule_mode"], "configured": False}
    return {"configured": True, **scheme_schedule_view(row)}


def transition_scheme(
    db_path: str, actor: Actor, scheme_id: str, action: Literal["activate", "deactivate", "rollback"],
    reason: str, key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """原子执行 activate/deactivate/rollback，并写幂等结果与审计。"""
    idem_key = validate_idempotency_key(key)
    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 2:
        raise validation_error("reason", "too_short", "原因去除空白后至少 2 个字符")
    if len(cleaned_reason) > 500:
        raise validation_error("reason", "too_long")
    request_sha = payload_hash({"action": action, "scheme_id": scheme_id, "reason": reason})
    scope = f"scheme.{action}:{scheme_id}"
    audit_action = {"activate": "SCHEME_ACTIVATED", "deactivate": "SCHEME_DEACTIVATED", "rollback": "SCHEME_ROLLED_BACK"}[action]

    def _abort_open_rollouts(conn: Any, target_scheme_id: str, moment: str, trigger: str) -> None:
        open_rows = conn.execute(
            "SELECT * FROM version_rollouts WHERE scheme_id=? AND status='canary'", (target_scheme_id,)
        ).fetchall()
        for open_row in open_rows:
            end_reason = f"方案状态变化自动结束灰度（{trigger}）"
            conn.execute(
                "UPDATE version_rollouts SET status='rolled_back', ended_at=?, ended_by=?, end_reason=? WHERE rollout_id=? AND status='canary'",
                (moment, actor.user_id, end_reason, open_row["rollout_id"]),
            )
            append_audit(
                conn, actor=actor, action="ROLLOUT_ROLLED_BACK", entity_type="rollout",
                entity_id=open_row["rollout_id"], from_state="canary", to_state="rolled_back",
                reason=end_reason,
                details={"scheme_id": target_scheme_id, "automatic": True, "trigger": trigger},
                request_id=request_id, occurred_at=moment,
            )

    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            target = conn.execute(
                """SELECT s.* FROM schemes s WHERE s.scheme_id=?
                   AND NOT EXISTS (SELECT 1 FROM scheme_deletions d WHERE d.scheme_id=s.scheme_id)""",
                (scheme_id,),
            ).fetchone()
            if target is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的方案不存在")
            status_before = target["status"]
            if action == "activate" and status_before != "draft":
                raise ApiError(409, "STATE_CONFLICT", "仅草稿方案可激活", {"current_status": status_before})
            if action == "deactivate" and status_before != "active":
                raise ApiError(409, "STATE_CONFLICT", "仅当前生效方案可停用", {"current_status": status_before})
            if action == "rollback" and (status_before != "inactive" or target["first_activated_at"] is None):
                raise ApiError(409, "STATE_CONFLICT", "仅曾生效且当前未生效的历史方案可回滚", {"current_status": status_before})

            now = now_utc()
            current_active = conn.execute(
                "SELECT * FROM schemes WHERE basin_id=? AND status='active'", (target["basin_id"],)
            ).fetchone()
            previous_active_id = current_active["scheme_id"] if current_active is not None else None
            displaced: dict[str, Any] | None = None
            if action == "activate" and current_active is not None:
                conn.execute(
                    "UPDATE schemes SET status='inactive', revision=revision+1, deactivated_at=? WHERE scheme_id=?",
                    (now, current_active["scheme_id"]),
                )
                _record_scheme_revision(conn, current_active["scheme_id"], "SCHEME_DISPLACED_BY_ACTIVATION", now)
                _abort_open_rollouts(conn, current_active["scheme_id"], now, "SCHEME_DISPLACED_BY_ACTIVATION")
                displaced = {"scheme_id": current_active["scheme_id"], "revision_before": int(current_active["revision"])}
            elif action == "rollback" and current_active is not None:
                conn.execute(
                    "UPDATE schemes SET status='inactive', revision=revision+1, deactivated_at=? WHERE scheme_id=?",
                    (now, current_active["scheme_id"]),
                )
                _record_scheme_revision(conn, current_active["scheme_id"], "SCHEME_DISPLACED_BY_ROLLBACK", now)
                _abort_open_rollouts(conn, current_active["scheme_id"], now, "SCHEME_DISPLACED_BY_ROLLBACK")
                displaced = {"scheme_id": current_active["scheme_id"], "revision_before": int(current_active["revision"])}

            if action == "deactivate":
                conn.execute(
                    "UPDATE schemes SET status='inactive', revision=revision+1, deactivated_at=? WHERE scheme_id=?",
                    (now, scheme_id),
                )
                previous_active_id = scheme_id
                _abort_open_rollouts(conn, scheme_id, now, "SCHEME_DEACTIVATED")
            elif action == "activate":
                conn.execute(
                    """UPDATE schemes SET status='active', revision=revision+1,
                              first_activated_at=COALESCE(first_activated_at, ?), deactivated_at=NULL
                       WHERE scheme_id=?""",
                    (now, scheme_id),
                )
            else:  # rollback：first_activated_at 保留首次生效时间，不覆盖历史。
                conn.execute(
                    "UPDATE schemes SET status='active', revision=revision+1, deactivated_at=NULL WHERE scheme_id=?",
                    (scheme_id,),
                )
            if action in ("activate", "rollback"):
                # 方案重新生效后从下一个本地计划时刻开始，不补跑停用期间的历史槽位。
                conn.execute(
                    "UPDATE scheme_schedules SET next_due_at=NULL WHERE scheme_id=? AND state='waiting'",
                    (scheme_id,),
                )
            target_after = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (scheme_id,)).fetchone()
            _record_scheme_revision(conn, scheme_id, audit_action, now)
            details: dict[str, Any] = {
                "previous_active_scheme_id": previous_active_id,
                "revision_before": int(target["revision"]),
                "revision_after": int(target_after["revision"]),
            }
            if displaced is not None:
                details["displaced_scheme_id"] = displaced["scheme_id"]
                details["displaced_revision_before"] = displaced["revision_before"]
                details["displaced_revision_after"] = displaced["revision_before"] + 1
            audit_id = append_audit(
                conn, actor=actor, action=audit_action, entity_type="scheme", entity_id=scheme_id,
                from_state=status_before, to_state="active" if action in ("activate", "rollback") else "inactive",
                reason=cleaned_reason, details=details, request_id=request_id, occurred_at=now,
            )
            body = {
                "action": audit_action,
                "scheme": scheme_view(target_after),
                "previous_active_scheme_id": previous_active_id,
                "audit_id": audit_id,
                "request_id": request_id,
            }
            headers = {"Location": f"/api/v1/schemes/{scheme_id}"}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, headers, now)
            conn.commit()
            return 200, body, headers
        except BaseException:
            conn.rollback()
            raise


def delete_scheme(
    db_path: str, actor: Actor, scheme_id: str, reason: str, key: str | None, request_id: str
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """删除未投入使用的草稿或已停用方案；保留原行、修订与追加式审计。

    删除采用墓碑而非物理删除：活动方案须先停用，已产生预报或调度结果的方案
    须保留可追溯性，均返回 STATE_CONFLICT。同键同载荷重放返回首次响应。
    """
    idem_key = validate_idempotency_key(key)
    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 2:
        raise validation_error("reason", "too_short", "原因去除空白后至少 2 个字符")
    if len(cleaned_reason) > 500:
        raise validation_error("reason", "too_long")
    if actor.user_id is None:
        raise ApiError(403, "ROLE_NOT_ALLOWED", "删除方案必须由已认证管理员执行")
    request_sha = payload_hash({"action": "delete", "scheme_id": scheme_id, "reason": reason})
    scope = f"scheme.delete:{scheme_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
            if cached is not None:
                conn.rollback()
                return cached
            target = conn.execute(
                """SELECT s.* FROM schemes s WHERE s.scheme_id=?
                   AND NOT EXISTS (SELECT 1 FROM scheme_deletions d WHERE d.scheme_id=s.scheme_id)""",
                (scheme_id,),
            ).fetchone()
            if target is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的方案不存在")
            status_before = target["status"]
            if status_before == "active":
                raise ApiError(409, "STATE_CONFLICT", "活动方案不可删除，请先停用", {"current_status": status_before})
            forecast_count = int(
                conn.execute("SELECT COUNT(*) AS n FROM forecasts WHERE scheme_id=?", (scheme_id,)).fetchone()["n"]
            )
            run_count = int(
                conn.execute(
                    """SELECT COUNT(*) AS n FROM schedule_runs r
                       JOIN scheme_schedules s ON s.scheme_id=r.scheme_id WHERE s.scheme_id=?""",
                    (scheme_id,),
                ).fetchone()["n"]
            )
            if forecast_count or run_count:
                raise ApiError(
                    409, "STATE_CONFLICT", "已产生预报或调度结果的方案须保留历史，请停用而不要删除",
                    {"forecasts": forecast_count, "schedule_runs": run_count},
                )
            rollout_count = int(
                conn.execute("SELECT COUNT(*) AS n FROM version_rollouts WHERE scheme_id=?", (scheme_id,)).fetchone()["n"]
            )
            if rollout_count:
                raise ApiError(
                    409, "STATE_CONFLICT", "已登记版本灰度记录的方案须保留历史，请停用而不要删除",
                    {"rollout_records": rollout_count},
                )
            now = now_utc()
            conn.execute(
                "INSERT INTO scheme_deletions(scheme_id,deleted_by,deleted_at,reason,request_id) VALUES(?,?,?,?,?)",
                (scheme_id, actor.user_id, now, cleaned_reason, request_id),
            )
            audit_id = append_audit(
                conn, actor=actor, action="SCHEME_DELETED", entity_type="scheme", entity_id=scheme_id,
                from_state=status_before, to_state="deleted", reason=cleaned_reason,
                details={
                    "scheme_id": scheme_id, "name": target["name"], "revision": int(target["revision"]),
                    "model_name": target["model_name"], "model_version": target["model_version"],
                    "param_set_name": target["param_set_name"], "param_set_version": target["param_set_version"],
                },
                request_id=request_id, occurred_at=now,
            )
            body = {
                "action": "SCHEME_DELETED",
                "scheme": scheme_view(target),
                "previous_active_scheme_id": None,
                "audit_id": audit_id,
                "request_id": request_id,
            }
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, {}, now)
            conn.commit()
            return 200, body, {}
        except BaseException:
            conn.rollback()
            raise


def list_audit_logs(
    db_path: str, *, entity_type: str | None = None, entity_id: str | None = None, action: str | None = None,
    actor_user_id: str | None = None, occurred_from: str | None = None, occurred_to: str | None = None,
    limit: int = 20, offset: int = 0,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    for column, value in (
        ("entity_type", entity_type), ("entity_id", entity_id), ("action", action),
        ("actor_user_id", actor_user_id),
    ):
        if value is not None:
            clauses.append(f"{column}=?")
            params.append(value)
    if occurred_from is not None:
        clauses.append("occurred_at>=?")
        params.append(occurred_from)
    if occurred_to is not None:
        clauses.append("occurred_at<=?")
        params.append(occurred_to)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with closing(connect(db_path)) as conn:
        total = conn.execute(f"SELECT COUNT(*) AS n FROM audit_logs{where}", params).fetchone()["n"]
        rows = conn.execute(
            f"SELECT * FROM audit_logs{where} ORDER BY occurred_at DESC, seq DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    return {"items": [audit_view(row) for row in rows], "total": int(total), "limit": limit, "offset": offset}

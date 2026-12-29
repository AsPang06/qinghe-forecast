"""二期补强：每日/汛期定时起报与可审计的滚动初态。

调度只对当前 active 的非手工方案生效。每个计划槽位在数据库中唯一；错过多个
槽位时只合并触发一次，不伪造补跑。每次领受来源场次下一段已验收降雨/蒸发，
首段使用冻结 manifest 初态，之后只接受上一段成功预报的 ``state_end``，不由
应用进程重算模型。模型失败/等待由任务状态自然反馈，绝不提前推进到下一段。
"""
from __future__ import annotations

import logging
import threading
from contextlib import closing
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable

from .errors import ApiError
from .forecasting import _build_snapshot, _verify_frozen_registry, parse_instant
from .governance import Actor, append_audit, new_id
from .storage import connect
from .timeutil import now_utc, parse_json

LOGGER = logging.getLogger("qinghe.scheduler")
CST = timezone(timedelta(hours=8), name="Asia/Shanghai")


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def next_due_after(now: datetime, schedule: Any) -> str:
    """返回严格晚于 ``now`` 的下一个本地计划时刻（UTC ISO）。"""
    if now.tzinfo is None:
        raise ValueError("timezone required")
    hour, minute = (int(part) for part in schedule["local_time"].split(":"))
    local_now = now.astimezone(CST)
    candidate = datetime.combine(local_now.date(), time(hour, minute), tzinfo=CST)
    if candidate <= local_now:
        candidate += timedelta(days=1)
    if schedule["schedule_mode"] == "flood_season":
        def in_season(day: datetime) -> bool:
            marker = day.strftime("%m-%d")
            return schedule["flood_start"] <= marker <= schedule["flood_end"]
        for _ in range(370):
            if in_season(candidate):
                break
            candidate += timedelta(days=1)
        else:  # 正常校验下不可达；即便配置损坏也不死循环。
            raise ValueError("no due time inside flood season")
    return _iso(candidate)


def _insert_skipped(conn: Any, schedule: Any, scheduled_for: str, offset: int, reason: str, now: str) -> None:
    conn.execute(
        """INSERT INTO schedule_runs(run_id,scheme_id,scheduled_for,forecast_id,input_offset,status,reason,created_at)
           VALUES(?,?,?,NULL,?,?,?,?)""",
        (new_id("srun_", 16), schedule["scheme_id"], scheduled_for, offset, "skipped", reason, now),
    )


def _tick_one(db_path: str, schedule: Any, now: datetime, request_id: str) -> tuple[str, str | None]:
    """返回 (结果, 新建预报 ID)。一个槽位只在本事务中落任务/游标。"""
    now_text = _iso(now)
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            current = conn.execute("SELECT * FROM scheme_schedules WHERE scheme_id=?", (schedule["scheme_id"],)).fetchone()
            scheme = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (schedule["scheme_id"],)).fetchone()
            if current is None or scheme is None or scheme["status"] != "active":
                conn.rollback()
                return "inactive", None
            if current["state"] != "waiting":
                conn.rollback()
                return current["state"], None
            if current["next_due_at"] is None:
                conn.execute(
                    "UPDATE scheme_schedules SET next_due_at=? WHERE scheme_id=?",
                    (next_due_after(now, current), current["scheme_id"]),
                )
                conn.commit()
                return "initialized", None
            if now < parse_instant(current["next_due_at"]):
                conn.rollback()
                return "waiting", None
            due = current["next_due_at"]
            offset = int(current["next_offset"])
            event = conn.execute("SELECT * FROM events WHERE event_id=?", (current["source_event_id"],)).fetchone()
            if event is None:
                raise ApiError(409, "STATE_CONFLICT", "调度来源场次不可用", {"reason": "schedule_source_unavailable"})
            lead = int(current["lead_periods"])
            total = int(event["n_periods"])
            state0: dict[str, Any] | None = None
            previous_id: str | None = None
            if offset > 0:
                previous = conn.execute(
                    """SELECT f.* FROM schedule_runs r JOIN forecasts f ON f.forecast_id=r.forecast_id
                       WHERE r.scheme_id=? AND r.input_offset=? AND r.status='created'
                       ORDER BY r.created_at DESC LIMIT 1""",
                    (current["scheme_id"], offset - lead),
                ).fetchone()
                if previous is None:
                    conn.rollback()
                    return "blocked", None
                if previous["task_status"] in ("queued", "running"):
                    # 到期槽位保持待办；前序成功后同一槽位才落库，避免跳过或重复。
                    conn.rollback()
                    return "waiting_predecessor", None
                if previous["task_status"] != "succeeded":
                    _insert_skipped(conn, current, due, offset, "predecessor_failed", now_text)
                    conn.execute(
                        "UPDATE scheme_schedules SET state='blocked',terminal_reason='PREDECESSOR_FAILED',next_due_at=NULL WHERE scheme_id=?",
                        (current["scheme_id"],),
                    )
                    conn.commit()
                    return "blocked", None
                previous_id = previous["forecast_id"]
                state0 = parse_json(previous["state_end_json"])
                if not isinstance(state0, dict):
                    raise ApiError(409, "STATE_CONFLICT", "上一段成功任务缺少滚动末态", {"reason": "rolling_state_unavailable"})
            # 先确认上一段确实成功，再判断是否还有下一段输入。特别是末段失败时，
            # 不能仅因游标恰好到达输入末尾就把终态写成 INPUT_EXHAUSTED，掩盖失败。
            if offset + lead > total:
                _insert_skipped(conn, current, due, offset, "input_exhausted", now_text)
                conn.execute(
                    "UPDATE scheme_schedules SET state='exhausted',terminal_reason='INPUT_EXHAUSTED',next_due_at=NULL WHERE scheme_id=?",
                    (current["scheme_id"],),
                )
                conn.commit()
                return "skipped", None

            _verify_frozen_registry(conn, scheme)
            created_at = now_utc()
            schema_user_id = str(current["created_by"])
            snapshot = _build_snapshot(
                conn, event, "window", lead, schema_user_id, created_at,
                start_index=offset, state0_override=state0,
                extra_source={
                    "initial_state_source": f"forecast:{previous_id}:state_end" if previous_id else "data/golden manifest events_index",
                    "schedule_id": current["scheme_id"],
                    "scheduled_for": due,
                    "input_offset": offset,
                },
            )
            schedule_user = conn.execute(
                "SELECT username,role FROM users WHERE user_id=?", (schema_user_id,)
            ).fetchone()
            actor = Actor(schema_user_id, "自动调度·" + str(schedule_user["username"]), schedule_user["role"])
            forecast_id = new_id("fc_", 16)
            from .rollout import resolve_forecast_versions

            versions, assignment = resolve_forecast_versions(conn, scheme, forecast_id, created_at)
            resolved_param = conn.execute(
                "SELECT yaml_sha256 FROM param_sets WHERE name=? AND version=?",
                (versions["param_set_name"], versions["param_set_version"]),
            ).fetchone()
            if resolved_param is None:
                raise ApiError(409, "STATE_CONFLICT", "方案引用的参数版本登记不可用", {"reason": "registry_unavailable"})
            rollout_details: dict[str, Any] = {}
            if assignment is not None:
                rollout_details = {
                    "rollout_id": assignment["rollout_id"], "cohort": assignment["cohort"], "bucket": assignment["bucket"],
                }
            forecast_audit_id = append_audit(
                conn, actor=actor, action="FORECAST_REQUESTED", entity_type="forecast", entity_id=forecast_id,
                from_state=None, to_state="queued", reason=None,
                details={
                    "scheme_id": scheme["scheme_id"], "scheme_revision": int(scheme["revision"]),
                    "snapshot_id": snapshot["snapshot_id"], "forecast_kind": "operational", "priority": "normal",
                    "trigger": "schedule", "scheduled_for": due, "input_offset": offset,
                    "previous_forecast_id": previous_id,
                    **rollout_details,
                },
                request_id=request_id, occurred_at=created_at,
            )
            conn.execute(
                """INSERT INTO forecasts(forecast_id,scheme_id,scheme_revision,snapshot_id,forecast_kind,priority,
                        task_status,publish_status,replay_of_forecast_id,requested_by,created_at,started_at,finished_at,
                        attempt_count,duration_ms,error_code,error_message,error_retryable,state_end_json,audit_id,request_id,
                        frozen_model_name,frozen_model_version,frozen_param_set_name,frozen_param_set_version,frozen_yaml_sha256)
                   VALUES(?,?,?,?, 'operational','normal','queued','draft',NULL,?,?,NULL,NULL,1,NULL,NULL,NULL,NULL,NULL,?,?,?,?,?,?,?)""",
                (
                    forecast_id, scheme["scheme_id"], int(scheme["revision"]), snapshot["snapshot_id"],
                    schema_user_id, created_at, forecast_audit_id, request_id, versions["model_name"], versions["model_version"],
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
            conn.execute(
                """INSERT INTO schedule_runs(run_id,scheme_id,scheduled_for,forecast_id,input_offset,status,reason,created_at)
                   VALUES(?,?,?,?,?,'created',NULL,?)""",
                (new_id("srun_", 16), current["scheme_id"], due, forecast_id, offset, created_at),
            )
            conn.execute(
                "UPDATE scheme_schedules SET next_offset=?,next_due_at=? WHERE scheme_id=?",
                (offset + lead, next_due_after(now, current), current["scheme_id"]),
            )
            conn.commit()
            return "created", forecast_id
        except BaseException:
            conn.rollback()
            raise


def run_schedule_tick(
    db_path: str, now: datetime | str | None = None, *, on_created: Callable[[str], None] | None = None,
    request_id: str | None = None,
) -> dict[str, int]:
    """处理当前 active 的调度方案；可由后台线程或验收脚本注入确定性时刻。"""
    instant = parse_instant(now) if now is not None else parse_instant(now_utc())
    rid = request_id or "sched_" + new_id("", 16)
    result = {"created": 0, "initialized": 0, "waiting": 0, "waiting_predecessor": 0, "skipped": 0, "blocked": 0, "errors": 0}
    with closing(connect(db_path)) as conn:
        rows = [dict(row) for row in conn.execute(
            """SELECT s.* FROM scheme_schedules s JOIN schemes m ON m.scheme_id=s.scheme_id
               WHERE m.status='active' ORDER BY s.scheme_id"""
        ).fetchall()]
    for schedule in rows:
        try:
            outcome, forecast_id = _tick_one(db_path, schedule, instant, rid)
            result[outcome] = result.get(outcome, 0) + 1
            if forecast_id and on_created is not None:
                on_created(forecast_id)
        except Exception as exc:
            result["errors"] += 1
            # 不写异常正文/凭据；调度器在下一轮可重试，问题保留在结构化日志。
            LOGGER.error("schedule tick failed scheme_id=%s error=%s", schedule["scheme_id"], type(exc).__name__)
    return result


class ScheduleWorker:
    def __init__(self, settings: Any, on_created: Callable[[str], None] | None = None) -> None:
        self.settings = settings
        self.on_created = on_created
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="qinghe-scheduler", daemon=True)
        self._thread.start()

    def notify(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def run_once(self) -> dict[str, int]:
        return run_schedule_tick(str(self.settings.app_db_path), on_created=self.on_created)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as exc:
                LOGGER.error("scheduler cycle failed: %s", type(exc).__name__)
            self._wake.wait(self.settings.schedule_poll_interval_seconds)
            self._wake.clear()

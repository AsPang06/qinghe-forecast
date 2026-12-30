"""青河流域洪水预报应用 API（核心业务贯通阶段：方案治理、冻结快照预报、结果查询与留痕）。"""
from __future__ import annotations

import asyncio
import os
import secrets
import time
from contextlib import asynccontextmanager, closing
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse, Response as FastApiResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import __version__ as APP_VERSION
from .adjustments import adjust_initial_state
from .errors import ApiError, install_error_handlers
from .forecast_worker import ForecastWorker
from .operations_worker import OperationsWorker
from .forecasting import (
    compare_forecasts, create_forecast, export_forecast_csv, export_forecast_error_analysis_csv,
    get_forecast_detail, list_forecasts, replay_forecast,
)
from .governance import (
    Actor, create_scheme, delete_scheme, get_scheme_schedule, list_audit_logs, list_schemes, transition_scheme,
)
from .observability import (
    ACCESS_LOGGER, HttpMetrics, configure_logging, log_event, runtime_snapshot,
)
from .products import get_forecast_product, get_product, issue_product, return_forecast
from .qc import acknowledge_alert, get_daily_monitoring
from .registry import verify_registered_param_set
from .rollout import (
    change_canary_percent, list_rollouts, param_set_view, promote_rollout, register_param_set,
    rollback_rollout, start_rollout,
)
from .scheduler import ScheduleWorker
from .security import bootstrap_application, create_session, hash_password, hash_session_token, verify_password
from .settings import Settings
from .storage import connect
from .warnings import acknowledge_warning, list_warnings
from .timeutil import now_utc, parse_json

ROLES = ("forecaster", "chief", "admin", "inspector")
# 顶层别名：api.py 使用 postponed annotations，局部 Literal 无法被 FastAPI 解析。
AuditAction = Literal[
    "SCHEME_CREATED", "SCHEME_ACTIVATED", "SCHEME_DEACTIVATED", "SCHEME_ROLLED_BACK", "SCHEME_DELETED",
    "PARAM_SET_REGISTERED", "ROLLOUT_STARTED", "ROLLOUT_PERCENT_CHANGED", "ROLLOUT_PROMOTED", "ROLLOUT_ROLLED_BACK",
    "FORECAST_REQUESTED", "FORECAST_SUCCEEDED", "FORECAST_FAILED", "FORECAST_REPLAYED",
    "FORECAST_INITIAL_STATE_ADJUSTED",
    "FORECAST_RETURNED", "PRODUCT_ISSUED", "PRODUCT_CORRECTION_ISSUED", "QC_ALERT_ACKNOWLEDGED",
    "FLOOD_WARNING_ACKNOWLEDGED",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(StrictModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ScheduleConfigRequest(StrictModel):
    local_time: str = Field(min_length=5, max_length=5, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    flood_start: str | None = Field(default=None, min_length=5, max_length=5)
    flood_end: str | None = Field(default=None, min_length=5, max_length=5)
    source_event_id: str = Field(min_length=1, max_length=128)
    lead_periods: int = Field(ge=1, le=1000)


class SchemeCreateRequest(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    basin_id: str = Field(min_length=1, max_length=64)
    model_name: Literal["xaj"]
    model_version: str = Field(min_length=1, max_length=64)
    param_set_name: str = Field(min_length=1, max_length=100)
    param_set_version: str = Field(min_length=1, max_length=64)
    schedule_mode: Literal["manual", "daily", "flood_season", "custom"]
    schedule: ScheduleConfigRequest | None = None


class SchemeTransitionRequest(StrictModel):
    reason: str = Field(min_length=2, max_length=500)


class ParamSetRegisterRequest(StrictModel):
    yaml_text: str = Field(min_length=1, max_length=200_000)
    reason: str = Field(min_length=2, max_length=500)


class RolloutStartRequest(StrictModel):
    target_model_name: Literal["xaj"]
    target_model_version: str = Field(min_length=1, max_length=64)
    target_param_set_name: str = Field(min_length=1, max_length=64)
    target_param_set_version: str = Field(min_length=1, max_length=64)
    canary_percent: int = Field(ge=1, le=99)
    reason: str = Field(min_length=2, max_length=500)


class RolloutCanaryRequest(StrictModel):
    canary_percent: int = Field(ge=1, le=99)
    reason: str = Field(min_length=2, max_length=500)


class RolloutReasonRequest(StrictModel):
    reason: str = Field(min_length=2, max_length=500)


class EventSelection(StrictModel):
    event_id: str = Field(min_length=1, max_length=128)


class WindowSelection(StrictModel):
    start_at: datetime
    end_at: datetime


class ForecastCreateRequest(StrictModel):
    scheme_id: str = Field(min_length=1, max_length=128)
    forecast_kind: Literal["historical_replay", "operational"]
    priority: Literal["normal", "urgent"] = "normal"
    input: EventSelection | WindowSelection


class StartForecastRequest(StrictModel):
    """保留给文档/未来动作扩展；当前预报与回放不需要请求体。"""

    pass


class ReviewRequest(StrictModel):
    opinion: str = Field(min_length=2, max_length=2000)


class IssueProductRequest(StrictModel):
    opinion: str = Field(min_length=2, max_length=2000)
    supersedes_product_id: str | None = Field(default=None, min_length=1)


class AcknowledgeAlertRequest(StrictModel):
    note: str | None = Field(default=None, max_length=500)


class AcknowledgeWarningRequest(StrictModel):
    note: str | None = Field(default=None, max_length=500)


class InitialStateRequest(StrictModel):
    state0: dict[str, Any]
    reason: str = Field(min_length=2, max_length=500)


class AuthContext:
    def __init__(self, user: dict[str, Any], token_hash: str | None = None, session: dict[str, Any] | None = None) -> None:
        self.user = user
        self.token_hash = token_hash
        self.session = session

    @property
    def user_id(self) -> str:
        return self.user["user_id"]

    @property
    def role(self) -> str:
        return self.user["role"]


def _parse_instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value or " " in value:
        return None
    return value


def _authenticate(db_path: Path, authorization: str | None, *, allow_revoked: bool = False) -> AuthContext:
    raw = _bearer(authorization)
    if not raw:
        raise ApiError(401, "AUTHENTICATION_REQUIRED", "未认证或会话已过期", headers={"WWW-Authenticate": "Bearer"})
    token_hash = hash_session_token(raw)
    with closing(connect(db_path)) as conn:
        row = conn.execute(
            """SELECT s.token_hash,s.user_id,s.created_at,s.expires_at,s.revoked_at,
                      u.username,u.role,u.is_active,u.last_login_at
               FROM sessions s JOIN users u ON u.user_id=s.user_id WHERE s.token_hash=?""",
            (token_hash,),
        ).fetchone()
    if row is None:
        raise ApiError(401, "AUTHENTICATION_REQUIRED", "未认证或会话已过期", headers={"WWW-Authenticate": "Bearer"})
    try:
        expired = _parse_instant(row["expires_at"]) <= datetime.now(timezone.utc)
    except (ValueError, TypeError):
        expired = True
    if expired or not row["is_active"] or (row["revoked_at"] is not None and not allow_revoked):
        raise ApiError(401, "AUTHENTICATION_REQUIRED", "未认证或会话已过期", headers={"WWW-Authenticate": "Bearer"})
    user = {"user_id": row["user_id"], "username": row["username"], "role": row["role"], "is_active": bool(row["is_active"])}
    session = {"token_hash": row["token_hash"], "user_id": row["user_id"], "created_at": row["created_at"], "expires_at": row["expires_at"], "revoked_at": row["revoked_at"]}
    return AuthContext(user, token_hash, session)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def current_user(request: Request, authorization: Annotated[str | None, Header()] = None) -> AuthContext:
    return _authenticate(_settings(request).app_db_path, authorization)


def require_roles(*allowed: str):
    def dependency(user: AuthContext = Depends(current_user)) -> AuthContext:
        if user.role not in allowed:
            raise ApiError(403, "ROLE_NOT_ALLOWED", "当前角色无权执行该操作", {"required_roles": list(allowed), "actual_role": user.role})
        return user

    return dependency


@lru_cache(maxsize=8)
def _dummy_password_hash(iterations: int) -> str:
    return hash_password("dummy-password-not-associated-with-any-account", iterations, b"\x00" * 16)


def _login_sync(db_path: Path, settings: Settings, username: str, password: str) -> dict[str, Any]:
    with closing(connect(db_path)) as conn:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        encoded = row["password_hash"] if row is not None else _dummy_password_hash(settings.password_iterations)
        # 对不存在/停用账号也执行同一慢哈希，降低用户名枚举的时序差异。
        matches = verify_password(password, encoded)
        if row is None or not matches or not row["is_active"]:
            raise ApiError(401, "INVALID_CREDENTIALS", "用户名或密码错误，或账号已停用")
        now = now_utc()
        token, expires_at = create_session(conn, row["user_id"], settings.session_ttl_minutes)
        conn.execute("UPDATE users SET last_login_at=? WHERE user_id=?", (now, row["user_id"]))
        conn.commit()
        user = {"user_id": row["user_id"], "username": row["username"], "role": row["role"], "is_active": bool(row["is_active"])}
    return {"access_token": token, "token_type": "bearer", "expires_at": expires_at, "user": user}


def _event_view(row: Any) -> dict[str, Any]:
    purpose = "validation" if row["role"] == "检验" else "calibration"
    return {"event_id": row["event_id"], "purpose": purpose, "start_at": row["start_time"], "end_at": row["end_time"], "n_periods": int(row["n_periods"]), "is_holdout": bool(row["is_holdout"])}


def _param_view(row: Any, artifact_row: Any | None = None) -> dict[str, Any]:
    if artifact_row is None and "source" in row.keys():
        artifact_row = {
            "source": row["source"], "registered_by": row["registered_by"], "registered_at": row["registered_at"],
        }
    return param_set_view(row, artifact_row)


def _alert_view(row: Any) -> dict[str, Any]:
    return {
        "alert_id": row["alert_id"], "batch_id": row["batch_id"], "event_id": row["event_id"], "obs_time": row["obs_time"],
        "station_code": row["station_code"], "column_name": row["column_name"], "rule_code": row["rule_code"], "severity": row["severity"],
        "message": row["message"], "status": row["status"], "detected_at": row["detected_at"], "notified_at": row["notified_at"],
        "notification_channels": parse_json(row["notification_channels"]) or [], "acknowledged_by": row["acknowledged_by"],
        "acknowledged_at": row["acknowledged_at"], "note": row["note"],
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate()
    bootstrap_application(settings)
    log_paths = configure_logging(settings)
    worker = ForecastWorker(settings)
    operations = OperationsWorker(settings)
    scheduler = ScheduleWorker(settings, on_created=lambda _forecast_id: worker.notify())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if settings.forecast_worker_enabled:
            worker.start()
        if settings.operations_worker_enabled:
            operations.start()
        if settings.forecast_worker_enabled and settings.schedule_worker_enabled:
            scheduler.start()
        try:
            yield
        finally:
            scheduler.stop()
            operations.stop()
            worker.stop()

    app = FastAPI(title="Qinghe Flood Forecast API", version=APP_VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.forecast_worker = worker
    app.state.operations_worker = operations
    app.state.schedule_worker = scheduler
    app.state.log_paths = log_paths
    app.state.started_monotonic = time.monotonic()
    app.state.http_metrics = HttpMetrics()
    install_error_handlers(app)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = "req_" + secrets.token_hex(12)
        request.state.request_id = rid
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
            request.app.state.http_metrics.observe(status_code, duration_ms)
            try:
                # 质量收口阶段访问日志：只记方法/路径/状态/耗时/关联 ID；不记 query、正文或凭据。
                log_event(
                    ACCESS_LOGGER, "http_request",
                    request_id=rid, method=request.method, path=request.url.path,
                    status=status_code, duration_ms=duration_ms,
                )
            except Exception:
                # 日志失败不得影响业务响应。
                pass

    @app.post("/api/v1/auth/login")
    async def login(payload: LoginRequest, request: Request):
        return await asyncio.to_thread(_login_sync, settings.app_db_path, settings, payload.username, payload.password)

    @app.get("/api/v1/auth/me")
    async def me(user: AuthContext = Depends(current_user)):
        return user.user

    @app.post("/api/v1/auth/logout", status_code=204)
    async def logout(request: Request, authorization: Annotated[str | None, Header()] = None):
        user = _authenticate(settings.app_db_path, authorization, allow_revoked=True)
        if user.session is not None and user.session["revoked_at"] is None:
            with closing(connect(settings.app_db_path)) as conn:
                conn.execute("UPDATE sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (now_utc(), user.token_hash))
                conn.commit()
        return Response(status_code=204)

    @app.get("/api/v1/events")
    async def events(user: AuthContext = Depends(require_roles(*ROLES))):
        with closing(connect(settings.app_db_path)) as conn:
            rows = conn.execute("SELECT * FROM events ORDER BY event_id").fetchall()
        items = [_event_view(row) for row in rows]
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/series/{station_code}")
    async def series(station_code: str, request: Request, event_id: str = Query(..., min_length=1), user: AuthContext = Depends(require_roles(*ROLES))):
        with closing(connect(settings.app_db_path)) as conn:
            station = conn.execute("SELECT * FROM stations WHERE station_code=?", (station_code,)).fetchone()
            if station is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的站点不存在")
            event = conn.execute("SELECT 1 FROM events WHERE event_id=?", (event_id,)).fetchone()
            if event is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的场次不存在")
            batch = conn.execute(
                "SELECT batch_id FROM data_batches WHERE event_id=? ORDER BY CASE WHEN source_name=? THEN 0 ELSE 1 END, imported_at DESC,rowid DESC LIMIT 1",
                (event_id, f"golden/{event_id}.csv"),
            ).fetchone()
            points: list[dict[str, Any]] = []
            summary = {"passed": 0, "warning": 0, "rejected": 0, "pending": 0}
            if batch is not None:
                rows = conn.execute("SELECT obs_time,value,value_status,qc_status FROM observations WHERE batch_id=? AND event_id=? AND station_code=? ORDER BY row_no", (batch["batch_id"], event_id, station_code)).fetchall()
                for row in rows:
                    points.append({"timestamp": row["obs_time"], "value": row["value"], "value_status": row["value_status"], "qc_status": row["qc_status"]})
                    summary[row["qc_status"]] = summary.get(row["qc_status"], 0) + 1
        return {"station_code": station["station_code"], "station_name": station["station_name"], "event_id": event_id, "unit": station["unit"], "points": points, "qc_summary": summary}

    @app.get("/api/v1/param-sets")
    async def param_sets(user: AuthContext = Depends(require_roles("admin"))):
        with closing(connect(settings.app_db_path)) as conn:
            rows = conn.execute(
                """SELECT p.*, a.source, a.registered_by
                   FROM param_sets p LEFT JOIN param_set_artifacts a
                     ON a.name=p.name AND a.version=p.version ORDER BY p.name,p.version"""
            ).fetchall()
        items = [_param_view(row, None) for row in rows]
        return {"items": items, "total": len(items)}

    @app.post("/api/v1/param-sets", status_code=201)
    async def param_set_register(
        payload: ParamSetRegisterRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("admin")),
    ):
        status, body, headers = await asyncio.to_thread(
            register_param_set, str(settings.app_db_path), Actor.from_user(user),
            payload.model_dump(mode="json"), idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.get("/api/v1/param-sets/{name}/{version}")
    async def param_set(name: str, version: str, user: AuthContext = Depends(require_roles("admin"))):
        with closing(connect(settings.app_db_path)) as conn:
            row = conn.execute(
                """SELECT p.*, a.source, a.registered_by
                   FROM param_sets p LEFT JOIN param_set_artifacts a
                     ON a.name=p.name AND a.version=p.version WHERE p.name=? AND p.version=?""",
                (name, version),
            ).fetchone()
        if row is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的参数集不存在")
        return _param_view(row)

    @app.get("/api/v1/qc/alerts")
    async def qc_alerts(
        status: Literal["open", "acknowledged", "closed"] | None = None,
        event_id: str | None = Query(None, min_length=1),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        user: AuthContext = Depends(require_roles("inspector", "admin")),
    ):
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            clauses.append("status=?")
            params.append(status)
        if event_id is not None:
            clauses.append("event_id=?")
            params.append(event_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with closing(connect(settings.app_db_path)) as conn:
            total = conn.execute(f"SELECT COUNT(*) AS n FROM qc_alerts{where}", params).fetchone()["n"]
            rows = conn.execute(f"SELECT * FROM qc_alerts{where} ORDER BY detected_at DESC,event_id,alert_id LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
        return {"items": [_alert_view(row) for row in rows], "total": int(total), "limit": limit, "offset": offset}

    @app.post("/api/v1/qc/alerts/{alert_id}/acknowledge")
    async def qc_alert_acknowledge(
        alert_id: str, request: Request, payload: AcknowledgeAlertRequest | None = None,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("inspector")),
    ):
        status, body, headers = await asyncio.to_thread(
            acknowledge_alert, str(settings.app_db_path), Actor.from_user(user), alert_id,
            None if payload is None else payload.note, idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.get("/api/v1/monitoring/daily")
    async def monitoring_daily(
        date: date = Query(...),
        user: AuthContext = Depends(require_roles("inspector", "admin")),
    ):
        return get_daily_monitoring(str(settings.app_db_path), date, rolling_days=settings.monitoring_rolling_days)

    # ------------------------------------------------------------------
    # O2 超警预警：预报成功时自动判别并推送；所有已认证角色可读，巡检员确认。
    # ------------------------------------------------------------------
    @app.get("/api/v1/warnings")
    async def warnings_list(
        status: Literal["open", "acknowledged", "closed"] | None = None,
        event_id: str | None = Query(None, min_length=1),
        source_kind: Literal["forecast", "observation"] | None = None,
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        user: AuthContext = Depends(require_roles(*ROLES)),
    ):
        return list_warnings(
            str(settings.app_db_path), status=status, event_id=event_id,
            source_kind=source_kind, limit=limit, offset=offset,
        )

    @app.post("/api/v1/warnings/{warning_id}/acknowledge")
    async def warning_acknowledge(
        warning_id: str, request: Request, payload: AcknowledgeWarningRequest | None = None,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("inspector")),
    ):
        status, body, headers = await asyncio.to_thread(
            acknowledge_warning, str(settings.app_db_path), Actor.from_user(user), warning_id,
            None if payload is None else payload.note, idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    # ------------------------------------------------------------------
    # 方案治理（核心业务贯通阶段 C1）：所有角色可读，仅 admin 可写。
    # ------------------------------------------------------------------
    @app.get("/api/v1/schemes")
    async def schemes_list(user: AuthContext = Depends(require_roles(*ROLES))):
        items = list_schemes(str(settings.app_db_path))
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/schemes/{scheme_id}")
    async def scheme_detail(scheme_id: str, user: AuthContext = Depends(require_roles(*ROLES))):
        items = list_schemes(str(settings.app_db_path), scheme_id=scheme_id)
        if not items:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的方案不存在")
        return items[0]

    @app.post("/api/v1/schemes", status_code=201)
    async def scheme_create(
        payload: SchemeCreateRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("admin")),
    ):
        status, body, headers = create_scheme(
            str(settings.app_db_path), Actor.from_user(user), payload.model_dump(mode="json", exclude_none=True),
            idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.delete("/api/v1/schemes/{scheme_id}")
    async def scheme_delete(
        scheme_id: str, payload: SchemeTransitionRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("admin")),
    ):
        status, body, headers = delete_scheme(
            str(settings.app_db_path), Actor.from_user(user), scheme_id, payload.reason,
            idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    def _transition(action: Literal["activate", "deactivate", "rollback"]):
        async def endpoint(
            scheme_id: str, payload: SchemeTransitionRequest, request: Request,
            idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
            user: AuthContext = Depends(require_roles("admin")),
        ):
            status, body, headers = transition_scheme(
                str(settings.app_db_path), Actor.from_user(user), scheme_id, action, payload.reason,
                idempotency_key, request.state.request_id,
            )
            return JSONResponse(status_code=status, content=body, headers=headers)

        endpoint.__name__ = f"scheme_{action}"
        return endpoint

    app.add_api_route("/api/v1/schemes/{scheme_id}/activate", _transition("activate"), methods=["POST"], status_code=200)
    app.add_api_route("/api/v1/schemes/{scheme_id}/deactivate", _transition("deactivate"), methods=["POST"], status_code=200)
    app.add_api_route("/api/v1/schemes/{scheme_id}/rollback", _transition("rollback"), methods=["POST"], status_code=200)

    @app.get("/api/v1/schemes/{scheme_id}/schedule")
    async def scheme_schedule(scheme_id: str, user: AuthContext = Depends(require_roles(*ROLES))):
        return get_scheme_schedule(str(settings.app_db_path), scheme_id)

    # ------------------------------------------------------------------
    # R4：版本灰度发布与回滚。全员可读，仅 admin 可发起/调整/晋级/回滚。
    # ------------------------------------------------------------------
    @app.get("/api/v1/schemes/{scheme_id}/rollouts")
    async def scheme_rollouts(scheme_id: str, user: AuthContext = Depends(require_roles(*ROLES))):
        items = list_rollouts(str(settings.app_db_path), scheme_id=scheme_id)
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/rollouts")
    async def rollouts_list(
        scheme_id: str | None = Query(None, min_length=1),
        user: AuthContext = Depends(require_roles(*ROLES)),
    ):
        items = list_rollouts(str(settings.app_db_path), scheme_id=scheme_id)
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/rollouts/{rollout_id}")
    async def rollout_detail(rollout_id: str, user: AuthContext = Depends(require_roles(*ROLES))):
        items = list_rollouts(str(settings.app_db_path), rollout_id=rollout_id)
        if not items:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的版本灰度记录不存在")
        return items[0]

    @app.post("/api/v1/schemes/{scheme_id}/rollouts", status_code=201)
    async def rollout_start(
        scheme_id: str, payload: RolloutStartRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("admin")),
    ):
        status, body, headers = await asyncio.to_thread(
            start_rollout, str(settings.app_db_path), Actor.from_user(user), scheme_id,
            payload.model_dump(mode="json"), idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.post("/api/v1/rollouts/{rollout_id}/canary")
    async def rollout_canary(
        rollout_id: str, payload: RolloutCanaryRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("admin")),
    ):
        status, body, headers = await asyncio.to_thread(
            change_canary_percent, str(settings.app_db_path), Actor.from_user(user), rollout_id,
            payload.model_dump(mode="json"), idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.post("/api/v1/rollouts/{rollout_id}/promote")
    async def rollout_promote(
        rollout_id: str, payload: RolloutReasonRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("admin")),
    ):
        status, body, headers = await asyncio.to_thread(
            promote_rollout, str(settings.app_db_path), Actor.from_user(user), rollout_id,
            payload.reason, idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.post("/api/v1/rollouts/{rollout_id}/rollback")
    async def rollout_rollback(
        rollout_id: str, payload: RolloutReasonRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("admin")),
    ):
        status, body, headers = await asyncio.to_thread(
            rollback_rollout, str(settings.app_db_path), Actor.from_user(user), rollout_id,
            payload.reason, idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    # ------------------------------------------------------------------
    # 预报与结果（核心业务贯通阶段 C2/C3）。POST 只入队，后台执行器异步调用独立模型服务。
    # ------------------------------------------------------------------
    @app.get("/api/v1/forecasts")
    async def forecasts_list(
        task_status: Literal["queued", "running", "succeeded", "failed"] | None = None,
        publish_status: Literal["draft", "returned", "issued"] | None = None,
        scheme_id: str | None = Query(None, min_length=1),
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        user: AuthContext = Depends(require_roles(*ROLES)),
    ):
        return list_forecasts(
            str(settings.app_db_path), task_status=task_status, publish_status=publish_status,
            scheme_id=scheme_id, limit=limit, offset=offset,
        )

    @app.post("/api/v1/forecasts", status_code=202)
    async def forecast_create(
        payload: ForecastCreateRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("forecaster")),
    ):
        status, body, headers = await asyncio.to_thread(
            create_forecast, str(settings.app_db_path), Actor.from_user(user),
            payload.model_dump(mode="json"), idempotency_key, request.state.request_id,
        )
        worker.notify()
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.get("/api/v1/forecasts/{forecast_id}")
    async def forecast_detail(forecast_id: str, user: AuthContext = Depends(require_roles(*ROLES))):
        return get_forecast_detail(
            str(settings.app_db_path), forecast_id,
            accuracy_grade_thresholds=settings.accuracy_grade_thresholds,
        )

    @app.post("/api/v1/forecasts/{forecast_id}/replay", status_code=202)
    async def forecast_replay(
        forecast_id: str, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("forecaster")),
    ):
        status, body, headers = await asyncio.to_thread(
            replay_forecast, str(settings.app_db_path), Actor.from_user(user), forecast_id,
            idempotency_key, request.state.request_id,
        )
        worker.notify()
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.post("/api/v1/forecasts/{forecast_id}/initial-state")
    async def forecast_initial_state(
        forecast_id: str, payload: InitialStateRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("chief")),
    ):
        status, body, headers = await asyncio.to_thread(
            adjust_initial_state, str(settings.app_db_path), Actor.from_user(user), forecast_id,
            payload.state0, payload.reason, idempotency_key, request.state.request_id,
        )
        worker.notify()
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.post("/api/v1/forecasts/{forecast_id}/return")
    async def forecast_return(
        forecast_id: str, payload: ReviewRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("chief")),
    ):
        status, body, headers = await asyncio.to_thread(
            return_forecast, str(settings.app_db_path), Actor.from_user(user), forecast_id,
            payload.opinion, idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.post("/api/v1/forecasts/{forecast_id}/issue", status_code=201)
    async def forecast_issue(
        forecast_id: str, payload: IssueProductRequest, request: Request,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        user: AuthContext = Depends(require_roles("chief")),
    ):
        status, body, headers = await asyncio.to_thread(
            issue_product, str(settings.app_db_path), Actor.from_user(user), forecast_id,
            payload.opinion, payload.supersedes_product_id, idempotency_key, request.state.request_id,
        )
        return JSONResponse(status_code=status, content=body, headers=headers)

    @app.get("/api/v1/forecasts/{forecast_id}/product")
    async def forecast_product(
        forecast_id: str, user: AuthContext = Depends(require_roles(*ROLES)),
    ):
        return get_forecast_product(str(settings.app_db_path), forecast_id)

    @app.get("/api/v1/products/{product_id}")
    async def product_detail(product_id: str, user: AuthContext = Depends(require_roles(*ROLES))):
        return get_product(str(settings.app_db_path), product_id)

    @app.get("/api/v1/forecasts/{forecast_id}/export")
    async def forecast_export(
        forecast_id: str, format: Literal["csv"] = "csv",
        user: AuthContext = Depends(require_roles(*ROLES)),
    ):
        text, filename = export_forecast_csv(str(settings.app_db_path), forecast_id)
        return FastApiResponse(
            content=("\ufeff" + text).encode("utf-8"), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/v1/forecasts/{forecast_id}/compare")
    async def forecast_compare(
        forecast_id: str, other_forecast_id: str = Query(..., min_length=1), format: Literal["json"] = "json",
        user: AuthContext = Depends(require_roles(*ROLES)),
    ):
        return compare_forecasts(str(settings.app_db_path), forecast_id, other_forecast_id)

    @app.get("/api/v1/forecasts/{forecast_id}/error-analysis")
    async def forecast_error_analysis(
        forecast_id: str, format: Literal["csv"] = "csv",
        user: AuthContext = Depends(require_roles(*ROLES)),
    ):
        text, filename = export_forecast_error_analysis_csv(str(settings.app_db_path), forecast_id)
        return FastApiResponse(
            content=("\ufeff" + text).encode("utf-8"), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Content-Type-Options": "nosniff"},
        )

    # ------------------------------------------------------------------
    # 审计（核心业务贯通阶段 C6）：仅 admin 可读，倒序并支持实体/动作/操作人/时间过滤。
    # ------------------------------------------------------------------
    @app.get("/api/v1/audit-logs")
    async def audit_logs(
        entity_type: str | None = Query(None, min_length=1),
        entity_id: str | None = Query(None, min_length=1),
        action: AuditAction | None = None,
        actor_user_id: str | None = Query(None, min_length=1),
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        user: AuthContext = Depends(require_roles("admin")),
    ):
        def bound(value: datetime | None) -> str | None:
            if value is None:
                return None
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

        return list_audit_logs(
            str(settings.app_db_path), entity_type=entity_type, entity_id=entity_id, action=action,
            actor_user_id=actor_user_id, occurred_from=bound(occurred_from), occurred_to=bound(occurred_to),
            limit=limit, offset=offset,
        )

    @app.get("/health")
    async def health(request: Request):
        checks: dict[str, dict[str, Any]] = {}
        started = time.perf_counter()
        try:
            with closing(connect(settings.app_db_path)) as conn:
                conn.execute("SELECT 1").fetchone()
            checks["database"] = {"status": "ok", "latency_ms": round((time.perf_counter() - started) * 1000.0, 3)}
        except Exception:
            checks["database"] = {"status": "unavailable", "message": "数据库不可用"}
        started = time.perf_counter()
        try:
            with closing(connect(settings.app_db_path)) as conn:
                rows = conn.execute("SELECT name,version FROM param_sets ORDER BY name,version").fetchall()
                if not rows:
                    raise ValueError("empty registry")
                for row in rows:
                    verify_registered_param_set(conn, row["name"], row["version"])
            checks["param_registry"] = {"status": "ok", "latency_ms": round((time.perf_counter() - started) * 1000.0, 3)}
        except Exception:
            checks["param_registry"] = {"status": "degraded", "message": "参数登记不可用或校验和不一致"}
        started = time.perf_counter()
        if not settings.internal_token:
            checks["model_service"] = {"status": "unavailable", "message": "模型服务尚未配置内部凭据"}
        else:
            try:
                async with httpx.AsyncClient(timeout=settings.model_request_timeout_seconds) as client:
                    result = await client.get(settings.model_url + "/health", headers={"X-Internal-Token": settings.internal_token})
                if result.status_code == 200 and result.json().get("status") == "ok":
                    checks["model_service"] = {"status": "ok", "latency_ms": round((time.perf_counter() - started) * 1000.0, 3)}
                else:
                    checks["model_service"] = {"status": "unavailable", "message": "模型服务不可用"}
            except Exception:
                checks["model_service"] = {"status": "unavailable", "message": "模型服务不可用"}
        try:
            with closing(connect(settings.app_db_path)) as conn:
                rows = dict(conn.execute("SELECT status,COUNT(*) FROM notifications GROUP BY status").fetchall())
                oldest = conn.execute(
                    "SELECT MIN(created_at) FROM notifications WHERE status IN ('pending','failed')"
                ).fetchone()[0]
            failed = int(rows.get("failed", 0))
            pending = int(rows.get("pending", 0))
            checks["notification_delivery"] = {
                "status": "degraded" if failed else "ok",
                "pending": pending, "delivered": int(rows.get("delivered", 0)), "failed": failed,
                "oldest_undelivered_at": oldest,
            }
            if failed:
                checks["notification_delivery"]["message"] = "存在未送达通知，请检查投递日志并按重试计划处理"
        except Exception:
            checks["notification_delivery"] = {"status": "degraded", "message": "通知台账不可查询"}
        # 质量收口阶段最小系统指标：只读基础存活信息与进程内中间件统计，不引入额外依赖。
        try:
            checks["runtime"] = {"status": "ok", **runtime_snapshot(settings, app.state.started_monotonic)}
        except Exception:
            checks["runtime"] = {"status": "ok", "message": "运行态指标暂不可得"}
        checks["http_requests"] = {"status": "ok", **app.state.http_metrics.snapshot()}
        overall = "ok" if all(item["status"] == "ok" for item in checks.values()) else "degraded"
        return {"status": overall, "service": "qinghe-forecast-api", "contract_version": APP_VERSION, "checked_at": now_utc(), "checks": checks}

    # 零构建的静态工作台骨架；业务数据只通过 /api/v1/* 接口获取。
    web_dir = Path(__file__).resolve().parents[2] / "web"
    if web_dir.is_dir():
        app.mount("/ui", StaticFiles(directory=web_dir, html=True), name="ui")

        @app.get("/", include_in_schema=False)
        async def ui_root():
            return RedirectResponse("/ui/")

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("QINGHE_BIND_HOST", "127.0.0.1"),
        port=int(os.environ.get("QINGHE_PORT", "8000")),
        log_level=os.environ.get("QINGHE_LOG_LEVEL", "info"),
    )

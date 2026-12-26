"""青河流域洪水预报应用 API（阶段 26：只读黄金观测/参数与模型服务网关健康）。"""
from __future__ import annotations

import asyncio
import os
import secrets
import time
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .config import ConfigError, PARAM_SETS_DIR, load_named_param_set
from .errors import ApiError, install_error_handlers
from .security import bootstrap_application, create_session, hash_password, hash_session_token, verify_password
from .settings import Settings
from .storage import connect, station_catalog
from .timeutil import now_utc, parse_json

ROLES = ("forecaster", "chief", "admin", "inspector")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(StrictModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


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


def _param_view(row: Any) -> dict[str, Any]:
    return {"name": row["name"], "version": row["version"], "yaml_sha256": row["yaml_sha256"], "parameters": parse_json(row["parameters_json"]), "provenance": parse_json(row["provenance_json"])}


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
    bootstrap_application(settings)
    app = FastAPI(title="Qinghe Flood Forecast API", version="0.1.0")
    app.state.settings = settings
    install_error_handlers(app)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = "req_" + secrets.token_hex(12)
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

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
            rows = conn.execute("SELECT * FROM param_sets ORDER BY name,version").fetchall()
        items = [_param_view(row) for row in rows]
        return {"items": items, "total": len(items)}

    @app.get("/api/v1/param-sets/{name}/{version}")
    async def param_set(name: str, version: str, user: AuthContext = Depends(require_roles("admin"))):
        with closing(connect(settings.app_db_path)) as conn:
            row = conn.execute("SELECT * FROM param_sets WHERE name=? AND version=?", (name, version)).fetchone()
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
                rows = conn.execute("SELECT name,version,file_name,yaml_sha256 FROM param_sets ORDER BY name,version").fetchall()
            if not rows:
                raise ValueError("empty registry")
            for row in rows:
                disk = load_named_param_set(row["name"])
                if disk.sha256 != row["yaml_sha256"] or disk.version != row["version"] or disk.path.name != row["file_name"]:
                    raise ValueError("checksum mismatch")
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
        overall = "ok" if all(item["status"] == "ok" for item in checks.values()) else "degraded"
        return {"status": overall, "service": "qinghe-forecast-api", "contract_version": "0.1.0", "checked_at": now_utc(), "checks": checks}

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

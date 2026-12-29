"""青河流域新安江模型服务（内部 API，使用 X-Internal-Token）。

作业先落 SQLite 再入 asyncio 队列；同一 ``request_id`` 只允许同一载荷。
模型版本/参数集由只读 YAML 与代码版本解析，不接受调用方透传的裸数值参数。
运行期登记的参数集由应用随请求携带不可变 YAML 文本与 SHA-256，本服务按同一
白名单与范围规则复核后使用，不依赖共享文件系统。
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
import uuid
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

import xaj
from xaj.model import simulate

from .config import ConfigError, load_named_param_set, load_param_set_text
from .errors import ApiError, install_error_handlers
from .settings import Settings
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json

logger = logging.getLogger("qinghe.model")

NonNegative = Annotated[float, Field(ge=0.0, allow_inf_nan=False)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class StateInput(StrictModel):
    WU: NonNegative
    WL: NonNegative
    WD: NonNegative
    S: NonNegative
    QS: NonNegative = 0.0
    QI: NonNegative = 0.0
    QG: NonNegative = 0.0


class ModelInput(StrictModel):
    rain_mm: list[NonNegative] = Field(min_length=1, max_length=10_000)
    evap_mm: list[NonNegative] = Field(min_length=1, max_length=10_000)
    state0: StateInput

    @model_validator(mode="after")
    def equal_lengths(self) -> "ModelInput":
        if len(self.rain_mm) != len(self.evap_mm):
            raise ValueError("rain_mm 与 evap_mm 长度必须一致")
        return self


class ModelParameterRef(StrictModel):
    model: Literal["xaj"]
    model_version: str = Field(min_length=1, max_length=64, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    param_set: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    param_set_version: str = Field(min_length=1, max_length=64, pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    # R4：运行期登记的参数集没有本地 YAML 文件；必须同时携带摘要与文本。
    param_set_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    param_set_yaml: str | None = Field(default=None, min_length=1, max_length=200_000)

    @model_validator(mode="after")
    def yaml_pair(self) -> "ModelParameterRef":
        if (self.param_set_sha256 is None) != (self.param_set_yaml is None):
            raise ValueError("param_set_sha256 与 param_set_yaml 必须同时提供")
        return self


class ModelRunRequest(StrictModel):
    request_id: str = Field(min_length=8, max_length=128)
    basin: Literal["qinghe"]
    params: ModelParameterRef
    input: ModelInput


MODEL_SCHEMA = """
CREATE TABLE IF NOT EXISTS model_jobs (
  job_id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL UNIQUE,
  request_hash TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
  payload_json TEXT NOT NULL,
  produced_by_model_version TEXT,
  created_at TEXT NOT NULL,
  enqueued_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  duration_ms REAL,
  result_json TEXT,
  error_code TEXT,
  error_message TEXT,
  error_retryable INTEGER
);
CREATE INDEX IF NOT EXISTS ix_model_jobs_status ON model_jobs(status, enqueued_at);
"""


def initialize_model_database(db_path: Path | str) -> None:
    with closing(connect(db_path)) as conn:
        conn.executescript(MODEL_SCHEMA)
        conn.commit()


class ModelExecutionError(Exception):
    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def validate_model_references(payload: ModelRunRequest):
    """存在性校验在受理前完成；不把未知版本变成运行期错误。"""

    issues: list[dict[str, str]] = []
    if payload.params.model_version != xaj.__version__:
        issues.append({"field": "params.model_version", "reason": "unknown_model_version"})
    parameter_set = None
    if payload.params.param_set_yaml is not None:
        try:
            parameter_set = load_param_set_text(
                payload.params.param_set_yaml, source="<registered>",
                expected_sha256=payload.params.param_set_sha256,
            )
        except ConfigError:
            issues.append({"field": "params.param_set_yaml", "reason": "invalid_parameter_set"})
        else:
            if parameter_set.name != payload.params.param_set:
                issues.append({"field": "params.param_set", "reason": "unknown_parameter_set"})
    else:
        try:
            parameter_set = load_named_param_set(payload.params.param_set)
        except (ConfigError, OSError):
            parameter_set = None
            issues.append({"field": "params.param_set", "reason": "unknown_parameter_set"})
    if parameter_set is not None and parameter_set.version != payload.params.param_set_version:
        issues.append({"field": "params.param_set_version", "reason": "unknown_parameter_set_version"})
    if issues:
        raise ApiError(422, "VALIDATION_ERROR", "模型引用不在已登记的版本中", {"issues": issues})
    return parameter_set


def request_digest(payload: ModelRunRequest) -> str:
    return hashlib.sha256(canonical_json(payload.model_dump(mode="json")).encode("utf-8")).hexdigest()


def _accepted(job_id: str, request_id: str, enqueued_at: str) -> dict[str, Any]:
    return {
        "job_id": job_id,
        "request_id": request_id,
        "status": "queued",
        "enqueued_at": enqueued_at,
        "status_url": f"/api/v1/models/xaj/jobs/{job_id}",
    }


def _simulate_job(db_path: Path, job_id: str) -> None:
    """在后台线程执行一个作业：落 running -> 无副作用计算 -> 落结果/脱敏错误。"""

    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT status,payload_json FROM model_jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None or row["status"] != "queued":
            conn.rollback()
            return
        started_at = now_utc()
        conn.execute("UPDATE model_jobs SET status='running',started_at=?,finished_at=NULL,duration_ms=NULL WHERE job_id=? AND status='queued'", (started_at, job_id))
        conn.commit()
    payload = json.loads(row["payload_json"])
    started_clock = time.perf_counter()
    result: dict[str, Any] | None = None
    error: ModelExecutionError | None = None
    try:
        reference = payload["params"]
        if reference["model"] != "xaj" or reference["model_version"] != xaj.__version__:
            raise ModelExecutionError("MODEL_VERSION_UNAVAILABLE", "模型版本不可用", False)
        try:
            if reference.get("param_set_yaml") is not None:
                parameter_set = load_param_set_text(
                    reference["param_set_yaml"], source="<registered>",
                    expected_sha256=reference.get("param_set_sha256"),
                )
            else:
                parameter_set = load_named_param_set(reference["param_set"])
        except (ConfigError, OSError):
            raise ModelExecutionError("PARAMETER_SET_UNAVAILABLE", "参数集版本不可用", False) from None
        if (
            parameter_set.version != reference["param_set_version"]
            or parameter_set.name != reference["param_set"]
        ):
            raise ModelExecutionError("PARAMETER_SET_UNAVAILABLE", "参数集版本不可用", False)
        inputs = payload["input"]
        state0 = inputs["state0"]
        output = simulate(inputs["rain_mm"], inputs["evap_mm"], parameter_set.to_engine(), state0)
        n = len(inputs["rain_mm"])
        points: list[dict[str, Any]] = []
        for i in range(n):
            point = {
                "period_index": i,
                "sim_q_m3s": float(output["Q"][i]),
                "q_in_m3s": float(output["Q_in"][i]),
                "qs_m3s": float(output["QS"][i]),
                "qi_m3s": float(output["QI"][i]),
                "qg_m3s": float(output["QG"][i]),
                "r_mm": float(output["R"][i]),
                "e_mm": float(output["E"][i]),
                "w_mm": float(output["W"][i]),
                "s_mm": float(output["S"][i]),
            }
            if any(not isinstance(point[key], float) or point[key] != point[key] or abs(point[key]) == float("inf") for key in point if key != "period_index"):
                raise ValueError("non-finite model output")
            points.append(point)
        state_end = {key: float(output["state_end"][key]) for key in ("WU", "WL", "WD", "S", "QS", "QI", "QG")}
        if any(not isinstance(value, float) or value != value or abs(value) == float("inf") for value in state_end.values()):
            raise ValueError("non-finite end state")
        result = {"points": points, "state_end": state_end}
    except ModelExecutionError as exc:
        error = exc
    except Exception:
        # 服务端日志保留可定位信息；作业 error 永不返回异常原串、路径或堆栈。
        logger.exception("model job failed job_id=%s", job_id)
        error = ModelExecutionError("MODEL_EXECUTION_FAILED", "模型计算失败，请稍后重试或联系管理员", True)
    duration_ms = round((time.perf_counter() - started_clock) * 1000.0, 3)
    finished_at = now_utc()
    with closing(connect(db_path)) as conn:
        if error is None:
            conn.execute(
                "UPDATE model_jobs SET status='succeeded',finished_at=?,duration_ms=?,result_json=?,produced_by_model_version=? WHERE job_id=? AND status='running'",
                (finished_at, duration_ms, canonical_json(result), xaj.__version__, job_id),
            )
        else:
            conn.execute(
                "UPDATE model_jobs SET status='failed',finished_at=?,duration_ms=?,error_code=?,error_message=?,error_retryable=? WHERE job_id=? AND status='running'",
                (finished_at, duration_ms, error.code, error.message, int(error.retryable), job_id),
            )
        conn.commit()


def job_view(row: Any) -> dict[str, Any]:
    view: dict[str, Any] = {
        "job_id": row["job_id"],
        "request_id": row["request_id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "duration_ms": row["duration_ms"],
    }
    if row["status"] == "succeeded":
        view["result"] = parse_json(row["result_json"])
    elif row["status"] == "failed":
        view["error"] = {"code": row["error_code"], "message": row["error_message"], "retryable": bool(row["error_retryable"])}
    return view


class ModelRuntime:
    """单服务进程的持久队列：提交落盘后才入队；重启重排 queued 作业。"""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.worker: asyncio.Task[None] | None = None

    async def start(self) -> None:
        initialize_model_database(self.db_path)
        with closing(connect(self.db_path)) as conn:
            conn.execute("UPDATE model_jobs SET status='queued',started_at=NULL WHERE status='running'")
            conn.commit()
            ids = [row["job_id"] for row in conn.execute("SELECT job_id FROM model_jobs WHERE status='queued' ORDER BY enqueued_at,rowid")]
        self.worker = asyncio.create_task(self._work(), name="qinghe-model-worker")
        for job_id in ids:
            self.queue.put_nowait(job_id)

    async def close(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            try:
                await self.worker
            except asyncio.CancelledError:
                pass
            self.worker = None

    async def _work(self) -> None:
        while True:
            job_id = await self.queue.get()
            try:
                await asyncio.to_thread(_simulate_job, self.db_path, job_id)
            except Exception:
                logger.exception("worker failed unexpectedly job_id=%s", job_id)
            finally:
                self.queue.task_done()

    async def submit(self, request_id: str, payload: ModelRunRequest, digest: str) -> tuple[dict[str, Any], bool]:
        """返回 (作业视图或受理视图, created)。不同载荷复用 request_id 时抛 409。"""

        payload_json = canonical_json(payload.model_dump(mode="json"))
        created_at = now_utc()

        def insert() -> tuple[dict[str, Any], bool, bool]:
            with closing(connect(self.db_path)) as conn:
                conn.execute("BEGIN IMMEDIATE")
                existing = conn.execute("SELECT * FROM model_jobs WHERE request_id=?", (request_id,)).fetchone()
                if existing is not None:
                    conn.rollback()
                    if existing["request_hash"] != digest:
                        return {}, False, True
                    return dict(existing), False, False
                job_id = "MJ-" + uuid.uuid4().hex[:20].upper()
                conn.execute(
                    "INSERT INTO model_jobs(job_id,request_id,request_hash,status,payload_json,created_at,enqueued_at) VALUES(?,?,?,?,?,?,?)",
                    (job_id, request_id, digest, "queued", payload_json, created_at, created_at),
                )
                conn.commit()
                return {"job_id": job_id, "request_id": request_id, "status": "queued", "created_at": created_at, "enqueued_at": created_at}, True, False

        row, created, conflict = await asyncio.to_thread(insert)
        if conflict:
            raise ApiError(409, "IDEMPOTENCY_KEY_REUSED", "该幂等键已用于不同的模型请求")
        if created:
            self.queue.put_nowait(row["job_id"])
            return _accepted(row["job_id"], request_id, created_at), True
        return _accepted(row["job_id"], request_id, row["enqueued_at"]), False

    async def fetch(self, job_id: str) -> dict[str, Any] | None:
        def read() -> dict[str, Any] | None:
            with closing(connect(self.db_path)) as conn:
                row = conn.execute("SELECT * FROM model_jobs WHERE job_id=?", (job_id,)).fetchone()
                return job_view(row) if row is not None else None

        return await asyncio.to_thread(read)


def _require_internal(request: Request, x_internal_token: Annotated[str | None, Header(alias="X-Internal-Token")] = None) -> None:
    settings: Settings = request.app.state.settings
    presented = (x_internal_token or "").encode("utf-8")
    expected = settings.internal_token.encode("utf-8")
    if not presented or not expected or not hmac.compare_digest(presented, expected):
        raise ApiError(401, "INTERNAL_AUTH_FAILED", "内部服务认证失败")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if not settings.internal_token:
        raise RuntimeError("模型服务需要配置 QINGHE_INTERNAL_TOKEN")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        runtime = app.state.runtime
        await runtime.start()
        try:
            yield
        finally:
            await runtime.close()

    app = FastAPI(title="Qinghe XAJ Model Service", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.runtime = ModelRuntime(settings.model_jobs_db_path)
    install_error_handlers(app)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = "req_" + secrets.token_hex(12)
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

    @app.get("/health", dependencies=[Depends(_require_internal)])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "qinghe-model-service", "engine_version": xaj.__version__}

    @app.post("/api/v1/models/xaj/run", status_code=202, dependencies=[Depends(_require_internal)])
    async def run_model(payload: ModelRunRequest, request: Request):
        validate_model_references(payload)
        # 修改后再次计算摘要，确保哈希与持久化使用的规范化 JSON 一致。
        digest = request_digest(payload)
        accepted, _ = await request.app.state.runtime.submit(payload.request_id, payload, digest)
        return accepted

    @app.get("/api/v1/models/xaj/jobs/{job_id}", dependencies=[Depends(_require_internal)])
    async def get_job(job_id: str, request: Request):
        job = await request.app.state.runtime.fetch(job_id)
        if job is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "模型作业不存在")
        return job

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("QINGHE_BIND_HOST", "127.0.0.1"),
        port=int(os.environ.get("QINGHE_PORT", "8001")),
        log_level=os.environ.get("QINGHE_LOG_LEVEL", "info"),
    )

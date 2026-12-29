"""应用侧预报执行器：经 HTTP 调用独立模型服务，校验结果并回填任务终态。

- 线程只通过公开模型 API 计算，不在应用进程重复实现新安江模型。
- 任务领取、终态回填各自一个 ``BEGIN IMMEDIATE`` 事务；模型调用在事务外。
- 任何网络/超时/模型错误都被映射为白名单错误码与脱敏中文消息；
  失败任务不写入 points/metrics/state_end。
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
import time
from contextlib import closing
from typing import Any

import httpx

from .forecasting import (
    METRIC_KEYS, POINT_VALUE_KEYS, STATE_KEYS, claim_next_forecast, mark_forecast_failed,
    mark_forecast_succeeded, record_forecast_attempt, recover_interrupted_forecasts,
)
from .observability import MODEL_CALL_LOGGER, log_event
from .settings import Settings
from .storage import connect

logger = logging.getLogger("qinghe.forecast_worker")
OP_NA_REASON = "运行态预报不纳入实测对比，误差指标为 NA"


def model_request_id_for(forecast_id: str, attempt: int) -> str:
    """每次尝试使用不同的模型侧 request_id，避免模型服务把重试当作幂等重放复用坏作业。"""
    return f"qhm-{forecast_id}" if int(attempt) <= 1 else f"qhm-{forecast_id}-r{int(attempt)}"


class ForecastFailure(Exception):
    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


class ForecastWorker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        try:
            recovered = recover_interrupted_forecasts(str(self.settings.app_db_path))
            if recovered:
                logger.warning("marked %d interrupted forecast(s) as failed", recovered)
        except Exception:
            logger.exception("failed to recover interrupted forecasts")
        self._thread = threading.Thread(target=self._loop, name="qinghe-forecast-worker", daemon=True)
        self._thread.start()

    def notify(self) -> None:
        self._wake.set()

    def stop(self, timeout: float | None = None) -> None:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None:
            wait_seconds = timeout if timeout is not None else float(self.settings.forecast_job_timeout_seconds) + 3.0
            thread.join(timeout=wait_seconds)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                row = claim_next_forecast(str(self.settings.app_db_path))
            except Exception:
                logger.exception("forecast claim failed")
                row = None
                self._wake.wait(self.settings.forecast_idle_wait_seconds)
                continue
            if row is None:
                self._wake.wait(self.settings.forecast_idle_wait_seconds)
                continue
            try:
                self._execute(row)
            except Exception:
                # _execute 已尽最大努力回填失败；这里只记录，绝不让线程退出。
                logger.exception("unexpected forecast worker loop error forecast_id=%s", row.get("forecast_id"))

    # -- one task ----------------------------------------------------------
    def _execute(self, row: dict[str, Any]) -> None:
        forecast_id = row["forecast_id"]
        started = time.perf_counter()
        max_attempts = 1 + max(0, int(self.settings.forecast_max_retries))
        attempt = 1
        try:
            while True:
                attempt_started = time.perf_counter()
                try:
                    result = self._run_remote(row, attempt)
                except ForecastFailure as exc:
                    will_retry = bool(exc.retryable and attempt < max_attempts and not self._stop.is_set())
                    self._log_model_call(
                        forecast_id, attempt, attempt_started, "failed",
                        error_code=exc.code, retryable=bool(exc.retryable), will_retry=will_retry,
                    )
                    if not will_retry:
                        raise
                    backoff = float(self.settings.forecast_retry_backoff_seconds) * (2 ** (attempt - 1))
                    logger.warning(
                        "model call failed; retry scheduled forecast_id=%s attempt=%d/%d code=%s backoff_ms=%.1f",
                        forecast_id, attempt + 1, max_attempts, exc.code, backoff * 1000.0,
                    )
                    # 使用 stop 事件等待：进程关闭时立即放弃重试并由外层按失败落库。
                    if self._stop.wait(backoff):
                        raise
                    attempt += 1
                    if not record_forecast_attempt(str(self.settings.app_db_path), forecast_id, attempt):
                        raise ForecastFailure(
                            "FORECAST_EXECUTION_FAILED", "预报任务状态已变化，重试无法继续，请重新发起", False,
                        ) from None
                    continue
                self._log_model_call(forecast_id, attempt, attempt_started, "succeeded")
                points, metrics, state_end = self._prepare_result(row, result)
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                mark_forecast_succeeded(str(self.settings.app_db_path), forecast_id, elapsed_ms, points, metrics, state_end)
                return
        except ForecastFailure as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            try:
                mark_forecast_failed(str(self.settings.app_db_path), forecast_id, exc.code, exc.message, exc.retryable, elapsed_ms)
            except Exception:
                logger.exception("failed to persist failed forecast forecast_id=%s", forecast_id)
        except Exception:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            logger.exception("forecast execution failed forecast_id=%s", forecast_id)
            try:
                mark_forecast_failed(
                    str(self.settings.app_db_path), forecast_id, "FORECAST_EXECUTION_FAILED",
                    "预报执行失败，请稍后重试或联系管理员", True, elapsed_ms,
                )
            except Exception:
                logger.exception("failed to persist unexpected forecast failure forecast_id=%s", forecast_id)

    def _log_model_call(
        self, forecast_id: str, attempt: int, started: float, outcome: str,
        *, error_code: str | None = None, retryable: bool | None = None, will_retry: bool | None = None,
    ) -> None:
        fields: dict[str, Any] = {
            "forecast_id": forecast_id,
            "attempt": attempt,
            "model_request_id": model_request_id_for(forecast_id, attempt),
            "outcome": outcome,
            "duration_ms": round((time.perf_counter() - started) * 1000.0, 3),
        }
        if error_code is not None:
            fields["error_code"] = error_code
        if retryable is not None:
            fields["retryable"] = bool(retryable)
        if will_retry is not None:
            fields["will_retry"] = bool(will_retry)
        try:
            log_event(MODEL_CALL_LOGGER, "model_call", **fields)
        except Exception:
            logger.exception("failed to write model call log forecast_id=%s attempt=%d", forecast_id, attempt)

    def _run_remote(self, row: dict[str, Any], attempt: int = 1) -> Any:
        if not self.settings.internal_token:
            raise ForecastFailure("MODEL_SERVICE_NOT_CONFIGURED", "模型服务尚未配置内部凭据，无法执行预报", False)
        with closing(connect(str(self.settings.app_db_path))) as conn:
            snapshot = conn.execute("SELECT * FROM input_snapshots WHERE snapshot_id=?", (row["snapshot_id"],)).fetchone()
            artifact = conn.execute(
                "SELECT yaml_text,yaml_sha256 FROM param_set_artifacts WHERE name=? AND version=?",
                (row["frozen_param_set_name"], row["frozen_param_set_version"]),
            ).fetchone()
        if snapshot is None:
            raise ForecastFailure("INPUT_SNAPSHOT_UNAVAILABLE", "预报的冻结输入快照不可用", False)
        if artifact is None or artifact["yaml_sha256"] != row["frozen_yaml_sha256"] or (
            hashlib.sha256(artifact["yaml_text"].encode("utf-8")).hexdigest() != artifact["yaml_sha256"]
        ):
            raise ForecastFailure("PARAMETER_SET_UNAVAILABLE", "预报的冻结参数集不可用", False)
        try:
            payload = json.loads(snapshot["payload_json"])
            model_request = {
                "request_id": model_request_id_for(row["forecast_id"], attempt),
                "basin": "qinghe",
                "params": {
                    "model": row["frozen_model_name"],
                    "model_version": row["frozen_model_version"],
                    "param_set": row["frozen_param_set_name"],
                    "param_set_version": row["frozen_param_set_version"],
                    "param_set_sha256": artifact["yaml_sha256"],
                    "param_set_yaml": artifact["yaml_text"],
                },
                "input": {
                    "rain_mm": payload["rain_mm"],
                    "evap_mm": payload["evap_mm"],
                    "state0": payload["state0"],
                },
            }
        except (KeyError, TypeError, ValueError):
            raise ForecastFailure("INPUT_SNAPSHOT_UNAVAILABLE", "预报的冻结输入快照不可用", False) from None

        timeout = float(self.settings.model_request_timeout_seconds)
        headers = {"X-Internal-Token": self.settings.internal_token}
        try:
            with httpx.Client(timeout=httpx.Timeout(timeout), trust_env=False) as client:
                try:
                    accepted = client.post(self.settings.model_url + "/api/v1/models/xaj/run", json=model_request, headers=headers)
                except httpx.RequestError:
                    raise ForecastFailure("MODEL_SERVICE_UNAVAILABLE", "模型服务不可用或请求超时，请稍后重试", True) from None
                if accepted.status_code not in (200, 201, 202):
                    raise ForecastFailure("MODEL_SERVICE_REJECTED", "模型服务拒绝了预报作业请求", False)
                try:
                    body = accepted.json()
                    status_url = body["status_url"]
                    if not isinstance(status_url, str) or not status_url.startswith("/api/v1/models/xaj/jobs/"):
                        raise ValueError("invalid status_url")
                except (ValueError, KeyError, TypeError):
                    raise ForecastFailure("MODEL_SERVICE_INVALID_RESPONSE", "模型服务返回了无法识别的受理响应", True) from None

                deadline = time.monotonic() + float(self.settings.forecast_job_timeout_seconds)
                while True:
                    try:
                        polled = client.get(self.settings.model_url + status_url, headers=headers)
                    except httpx.RequestError:
                        raise ForecastFailure("MODEL_SERVICE_UNAVAILABLE", "模型服务不可用或请求超时，请稍后重试", True) from None
                    if polled.status_code != 200:
                        raise ForecastFailure("MODEL_SERVICE_ERROR", "模型服务暂时无法返回作业状态，请稍后重试", True)
                    try:
                        job = polled.json()
                        status = job["status"]
                    except (ValueError, KeyError, TypeError):
                        raise ForecastFailure("MODEL_SERVICE_INVALID_RESPONSE", "模型服务返回了无法识别的作业状态", True) from None
                    if status == "succeeded":
                        return job.get("result")
                    if status == "failed":
                        error = job.get("error")
                        if not isinstance(error, dict):
                            error = {}
                        code = str(error.get("code") or "MODEL_EXECUTION_FAILED")[:64]
                        message = str(error.get("message") or "模型计算失败，请稍后重试或联系管理员")[:300]
                        raise ForecastFailure(code, message, bool(error.get("retryable", False)))
                    if status not in ("queued", "running"):
                        raise ForecastFailure("MODEL_SERVICE_INVALID_RESPONSE", "模型服务返回了非法作业状态", False)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ForecastFailure("MODEL_JOB_TIMEOUT", "模型计算超时，请稍后重试", True)
                    time.sleep(min(float(self.settings.forecast_poll_interval_seconds), remaining))
        except httpx.RequestError:
            raise ForecastFailure("MODEL_SERVICE_UNAVAILABLE", "模型服务不可用或请求超时，请稍后重试", True) from None

    def _prepare_result(self, row: dict[str, Any], result: Any) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
        """严格校验模型输出；不完整/非有限结果整体判失败，不输出半截过程线。"""
        with closing(connect(str(self.settings.app_db_path))) as conn:
            snapshot = conn.execute("SELECT payload_json FROM input_snapshots WHERE snapshot_id=?", (row["snapshot_id"],)).fetchone()
        try:
            payload = json.loads(snapshot["payload_json"])
            timestamps = payload["timestamps"]
            rain = payload["rain_mm"]
            evap = payload["evap_mm"]
            observed = payload["observed_q_m3s"]
            n = len(timestamps)
            if len(rain) != n or len(evap) != n or len(observed) != n or n < 1:
                raise ValueError("snapshot lengths")
        except Exception:
            raise ForecastFailure("INPUT_SNAPSHOT_UNAVAILABLE", "预报的冻结输入快照不完整", False) from None

        def invalid() -> ForecastFailure:
            return ForecastFailure("MODEL_RESULT_INVALID", "模型返回结果未通过完整性校验", False)

        if not isinstance(result, dict):
            raise invalid()
        raw_points = result.get("points")
        raw_end = result.get("state_end")
        if not isinstance(raw_points, list) or len(raw_points) != n or not isinstance(raw_end, dict):
            raise invalid()
        points: list[dict[str, Any]] = []
        simulated: list[float] = []
        for index, raw in enumerate(raw_points):
            if not isinstance(raw, dict):
                raise invalid()
            raw_index = raw.get("period_index")
            if not isinstance(raw_index, int) or isinstance(raw_index, bool) or raw_index != index:
                raise invalid()
            point: dict[str, Any] = {
                "period_index": index,
                "timestamp": timestamps[index],
                "rain_mm": float(rain[index]),
                "evap_mm": float(evap[index]),
                "observed_q_m3s": float(observed[index]) if row["forecast_kind"] == "historical_replay" else None,
            }
            for key in POINT_VALUE_KEYS:
                value = raw.get(key)
                if not _finite_number(value) or float(value) < 0.0:
                    raise invalid()
                point[key] = float(value)
            points.append(point)
            simulated.append(point["sim_q_m3s"])
        state_end: dict[str, float] = {}
        for key in STATE_KEYS:
            value = raw_end.get(key)
            if not _finite_number(value) or float(value) < 0.0:
                raise invalid()
            state_end[key] = float(value)

        if row["forecast_kind"] == "operational":
            metrics: dict[str, Any] = {key: None for key in METRIC_KEYS}
            metrics["na_reason"] = OP_NA_REASON
            return points, metrics, state_end

        # 历史回放：仅当实测完整时调用一期 metrics.py 计算；Future/缺测应为 NA。
        if not all(_finite_number(value) and float(value) >= 0.0 for value in observed) or not all(_finite_number(p["observed_q_m3s"]) for p in points):
            metrics = {key: None for key in METRIC_KEYS}
            metrics["na_reason"] = "实测流量不完整，无法计算误差指标"
            return points, metrics, state_end
        from xaj.metrics import evaluate

        try:
            raw_metrics = evaluate([float(v) for v in observed], simulated)
        except Exception:
            raw_metrics = {}
        mapping = {
            "dc": "dc", "rmse": "rmse", "kge": "kge", "peak_obs_m3s": "peak_obs", "peak_sim_m3s": "peak_sim",
            "peak_err_pct": "peak_err_pct", "peak_time_err_h": "peak_time_err_h",
            "runoff_depth_obs_mm": "vol_obs_mm", "runoff_depth_sim_mm": "vol_sim_mm",
            "runoff_depth_err_pct": "vol_err_pct",
        }
        metrics = {}
        for target, source in mapping.items():
            value = raw_metrics.get(source)
            metrics[target] = float(value) if _finite_number(value) else None
        if metrics["dc"] is None or metrics["rmse"] is None:
            metrics["na_reason"] = "实测或模拟序列统计条件不足，部分误差指标不可计算"
        else:
            metrics["na_reason"] = "部分误差指标因序列统计条件不足不可计算" if any(value is None for value in metrics.values()) else None
        return points, metrics, state_end

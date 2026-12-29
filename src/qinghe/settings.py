"""运行配置，只从环境变量读取，不把令牌或口令写入代码仓库。"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

from .config import ROOT


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _positive_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 必须为正整数") from exc
    if value <= 0:
        raise ValueError(f"{name} 必须为正整数")
    return value


def _positive_float(name: str, default: float) -> float:
    raw = _env(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 必须为正数") from exc
    if not value > 0 or value == float("inf"):
        raise ValueError(f"{name} 必须为正数")
    return value


def _nonnegative_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} 必须为非负整数") from exc
    if value < 0:
        raise ValueError(f"{name} 必须为非负整数")
    return value


def _grade_thresholds(name: str, default: tuple[float, float, float]) -> tuple[float, float, float]:
    """解析甲/乙/丙三级 DC 阈值；必须严格递减且落在 [0, 1) 内。"""
    raw = _env(name)
    if not raw:
        return default
    parts = [part.strip() for part in raw.split(",")]
    if len(parts) != 3:
        raise ValueError(f"{name} 必须为三个以逗号分隔的数值（甲,乙,丙）")
    try:
        values = tuple(float(part) for part in parts)
    except ValueError as exc:
        raise ValueError(f"{name} 必须为三个以逗号分隔的数值（甲,乙,丙）") from exc
    if any(not math.isfinite(value) or value < 0 or value >= 1 for value in values):
        raise ValueError(f"{name} 的阈值必须位于 [0, 1) 且为有限数")
    if not (values[0] > values[1] > values[2]):
        raise ValueError(f"{name} 的阈值必须严格递减（甲 > 乙 > 丙）")
    return values  # type: ignore[return-value]


@dataclass(frozen=True)
class Settings:
    """应用和模型服务的可注入配置。

    ``internal_token`` 只用于应用 -> 模型服务。模型服务在没有配置令牌时
    拒绝启动；应用允许启动，但健康检查会如实把模型依赖报告为不可用。
    """

    app_db_path: Path
    model_jobs_db_path: Path
    model_url: str
    internal_token: str
    session_ttl_minutes: int
    bootstrap_password: str
    password_iterations: int
    model_request_timeout_seconds: float
    # 核心业务贯通阶段预报后台执行器：短轮询独立模型服务；超时为总作业上限。
    forecast_poll_interval_seconds: float = 0.05
    forecast_job_timeout_seconds: float = 20.0
    forecast_idle_wait_seconds: float = 0.2
    forecast_worker_enabled: bool = True
    # 业务闭环阶段通知与巡检：inbox 中每个 <event_id>*.csv 被吸收为独立质控来报。
    operations_worker_enabled: bool = True
    operations_poll_interval_seconds: float = 5.0
    operations_inbox_dir: Path | None = None
    notification_log_path: Path | None = None
    notification_webhook_url: str = ""
    notification_webhook_timeout_seconds: float = 3.0
    notification_retry_seconds: float = 30.0
    # R8：企业微信群机器人专用渠道（msgtype=text，校验 errcode）；地址含密钥，仅从环境变量读取并脱敏落日志。
    notification_wecom_webhook_url: str = ""
    # 二期补强：每日/汛期自动调度。调度线程只落 queued 任务，模型由预报执行器异步调用。
    schedule_worker_enabled: bool = True
    schedule_poll_interval_seconds: float = 5.0
    # 质量收口阶段可观测性与重试：访问/模型调用日志写入独立 JSON Lines 文件。
    forecast_max_retries: int = 2
    forecast_retry_backoff_seconds: float = 0.25
    log_dir: Path | None = None
    # 二期补强 R1：运行时可配置的运行阈值（默认保持既有行为）。
    monitoring_rolling_days: int = 7
    accuracy_grade_thresholds: tuple[float, float, float] = (0.90, 0.70, 0.50)

    def validate(self) -> None:
        """启动时校验运行配置的合法性，非法值直接阻止服务带病启动。"""
        timeout = self.model_request_timeout_seconds
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or float(timeout) <= 0:
            raise ValueError("model_request_timeout_seconds 必须为正的有限数")
        if isinstance(self.monitoring_rolling_days, bool) or not isinstance(self.monitoring_rolling_days, int) or self.monitoring_rolling_days < 1:
            raise ValueError("monitoring_rolling_days 必须为正整数")
        thresholds = self.accuracy_grade_thresholds
        if (
            not isinstance(thresholds, (tuple, list)) or len(thresholds) != 3
            or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or not (0 <= float(value) < 1) for value in thresholds)
            or not (thresholds[0] > thresholds[1] > thresholds[2])
        ):
            raise ValueError("accuracy_grade_thresholds 必须为三个严格递减且位于 [0, 1) 的阈值")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            app_db_path=Path(_env("QINGHE_APP_DB_PATH") or ROOT / "var" / "qinghe-app.sqlite3"),
            model_jobs_db_path=Path(_env("QINGHE_MODEL_DB_PATH") or ROOT / "var" / "qinghe-model.sqlite3"),
            model_url=(_env("QINGHE_MODEL_URL") or "http://127.0.0.1:8001").rstrip("/"),
            internal_token=_env("QINGHE_INTERNAL_TOKEN"),
            session_ttl_minutes=_positive_int("QINGHE_SESSION_TTL_MINUTES", 30),
            bootstrap_password=os.environ.get("QINGHE_BOOTSTRAP_PASSWORD", ""),
            password_iterations=_positive_int("QINGHE_PASSWORD_ITERATIONS", 210_000),
            model_request_timeout_seconds=_positive_float("QINGHE_MODEL_REQUEST_TIMEOUT_SECONDS", 1.5),
            forecast_poll_interval_seconds=_positive_float("QINGHE_FORECAST_POLL_INTERVAL_SECONDS", 0.05),
            forecast_job_timeout_seconds=_positive_float("QINGHE_FORECAST_JOB_TIMEOUT_SECONDS", 20.0),
            forecast_idle_wait_seconds=_positive_float("QINGHE_FORECAST_IDLE_WAIT_SECONDS", 0.2),
            forecast_worker_enabled=_env("QINGHE_FORECAST_WORKER_ENABLED").lower() not in {"0", "false", "off", "no"},
            operations_worker_enabled=_env("QINGHE_OPERATIONS_WORKER_ENABLED").lower() not in {"0", "false", "off", "no"},
            operations_poll_interval_seconds=_positive_float("QINGHE_OPERATIONS_POLL_INTERVAL_SECONDS", 5.0),
            operations_inbox_dir=Path(_env("QINGHE_QC_INBOX_DIR")) if _env("QINGHE_QC_INBOX_DIR") else None,
            notification_log_path=Path(_env("QINGHE_NOTIFICATION_LOG_PATH")) if _env("QINGHE_NOTIFICATION_LOG_PATH") else None,
            notification_webhook_url=_env("QINGHE_NOTIFICATION_WEBHOOK_URL"),
            notification_webhook_timeout_seconds=_positive_float("QINGHE_NOTIFICATION_WEBHOOK_TIMEOUT_SECONDS", 3.0),
            notification_retry_seconds=_positive_float("QINGHE_NOTIFICATION_RETRY_SECONDS", 30.0),
            notification_wecom_webhook_url=_env("QINGHE_NOTIFICATION_WECOM_WEBHOOK_URL"),
            schedule_worker_enabled=_env("QINGHE_SCHEDULE_WORKER_ENABLED").lower() not in {"0", "false", "off", "no"},
            schedule_poll_interval_seconds=_positive_float("QINGHE_SCHEDULE_POLL_INTERVAL_SECONDS", 5.0),
            forecast_max_retries=_nonnegative_int("QINGHE_FORECAST_MAX_RETRIES", 2),
            forecast_retry_backoff_seconds=_positive_float("QINGHE_FORECAST_RETRY_BACKOFF_SECONDS", 0.25),
            log_dir=Path(_env("QINGHE_LOG_DIR")) if _env("QINGHE_LOG_DIR") else None,
            monitoring_rolling_days=_positive_int("QINGHE_MONITORING_ROLLING_DAYS", 7),
            accuracy_grade_thresholds=_grade_thresholds("QINGHE_ACCURACY_GRADE_THRESHOLDS", (0.90, 0.70, 0.50)),
        )

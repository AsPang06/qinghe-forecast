"""运行配置，只从环境变量读取，不把令牌或口令写入代码仓库。"""

from __future__ import annotations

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
            model_request_timeout_seconds=1.5,
        )

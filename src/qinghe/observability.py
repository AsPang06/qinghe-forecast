"""质量收口阶段可观测性：JSON Lines 访问日志、模型调用日志与进程内 HTTP 统计。

日志只记录路由路径、状态码、耗时与关联 ID，不记录请求体、查询串、口令或令牌。
``configure_logging`` 可重复调用：每次替换专用 logger 上的旧文件 handler，
因此同一进程内创建多个 app 时日志始终写到最新配置的目录。
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .settings import Settings

ACCESS_LOGGER_NAME = "qinghe.access"
MODEL_CALL_LOGGER_NAME = "qinghe.model_call"
ACCESS_LOGGER = logging.getLogger(ACCESS_LOGGER_NAME)
MODEL_CALL_LOGGER = logging.getLogger(MODEL_CALL_LOGGER_NAME)
_LOG_FILES = {"access": "access.jsonl", "model_call": "model-calls.jsonl"}


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class JsonLineFormatter(logging.Formatter):
    """一行一个 JSON 对象；``record.fields`` 中的键平铺到顶层。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": utc_timestamp(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


class JsonLinesFileHandler(logging.Handler):
    """按需打开/追加/关闭的单行 JSON 文件 handler。

    Windows 上长期持有文件句柄会让测试临时目录或轮转删除失败；这里每次写入
    即关闭，并用锁保证同一 handler 的并发写入不交叠。
    """

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = Path(path)
        self._lock = threading.Lock()
        self.setFormatter(JsonLineFormatter())

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
            with self._lock, open(self.path, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(line + "\n")
        except Exception:
            self.handleError(record)


def resolve_log_dir(settings: Settings) -> Path:
    return settings.log_dir if settings.log_dir is not None else Path(settings.app_db_path).parent / "logs"


def configure_logging(settings: Settings) -> dict[str, Path]:
    """为访问/模型调用 logger 挂上独立 JSONL 文件 handler，返回实际日志文件路径。"""
    log_dir = resolve_log_dir(settings)
    log_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for key, logger in (("access", ACCESS_LOGGER), ("model_call", MODEL_CALL_LOGGER)):
        path = log_dir / _LOG_FILES[key]
        logger.setLevel(logging.INFO)
        logger.propagate = False
        for handler in list(logger.handlers):
            if getattr(handler, "_qinghe_jsonl", False):
                logger.removeHandler(handler)
                handler.close()
        handler = JsonLinesFileHandler(path)
        handler._qinghe_jsonl = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
        paths[key] = path
    return paths


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    logger.info(event, extra={"fields": fields})


class HttpMetrics:
    """基础 HTTP 中间件统计：请求总数、状态类分布、平均/最大耗时与最近 P95。"""

    def __init__(self, recent_limit: int = 500) -> None:
        self._lock = threading.Lock()
        self._total = 0
        self._classes: Counter[str] = Counter()
        self._duration_total_ms = 0.0
        self._max_ms = 0.0
        self._recent: deque[float] = deque(maxlen=recent_limit)

    def observe(self, status_code: int, duration_ms: float) -> None:
        status_class = f"{int(status_code) // 100}xx"
        with self._lock:
            self._total += 1
            self._classes[status_class] += 1
            self._duration_total_ms += duration_ms
            self._max_ms = max(self._max_ms, duration_ms)
            self._recent.append(duration_ms)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            total = self._total
            classes = {key: int(self._classes.get(key, 0)) for key in ("1xx", "2xx", "3xx", "4xx", "5xx") if self._classes.get(key)}
            recent = sorted(self._recent)
            avg = round(self._duration_total_ms / total, 3) if total else None
            p95 = recent[min(len(recent) - 1, int(len(recent) * 0.95))] if recent else None
            return {
                "total_requests": total,
                "status_classes": classes,
                "avg_duration_ms": avg,
                "p95_duration_ms": round(p95, 3) if p95 is not None else None,
                "max_duration_ms": round(self._max_ms, 3) if total else None,
            }


def runtime_snapshot(settings: Settings, started_monotonic: float) -> dict[str, Any]:
    """进程/存储基础存活指标；任何一项不可得时为 null，不伪造数值。"""
    import os
    import shutil
    import threading

    db_path = Path(settings.app_db_path)
    db_bytes: int | None = None
    disk_free_bytes: int | None = None
    try:
        db_bytes = db_path.stat().st_size
    except OSError:
        db_bytes = None
    try:
        anchor = db_path.parent if db_path.parent.exists() else Path.cwd()
        disk_free_bytes = int(shutil.disk_usage(anchor).free)
    except OSError:
        disk_free_bytes = None
    return {
        "pid": os.getpid(),
        "uptime_seconds": round(max(0.0, time.monotonic() - started_monotonic), 3),
        "active_threads": threading.active_count(),
        "app_db_bytes": db_bytes,
        "disk_free_bytes": disk_free_bytes,
    }

"""时间与 JSON 小工具：业务时间固定为 Asia/Shanghai。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

SHANGHAI = timezone(timedelta(hours=8), name="Asia/Shanghai")


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def localize(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("业务时间缺少时区")
    return value.astimezone(SHANGHAI).isoformat(timespec="seconds")


def parse_local_minute(value: str) -> datetime:
    """解析黄金 CSV 的本地无偏移时间（如 2023-06-22 00:00）。"""

    parsed = datetime.strptime(value.strip(), "%Y-%m-%d %H:%M")
    return parsed.replace(tzinfo=SHANGHAI)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def parse_json(value: str | None) -> Any:
    return None if value is None else json.loads(value)

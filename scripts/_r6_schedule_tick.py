"""R6 浏览器验收辅助：以确定性时刻驱动调度游标（与 app 进程共用同一 SQLite）。

用法：python _r6_schedule_tick.py <app_db_path> <utc_instant>
输出：run_schedule_tick 返回的计数 JSON。仅用于验收脚本在真实进程中注入确定时刻，
等价于后台 ScheduleWorker 在到期时刻触发的同一份 tick；不改写业务代码。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from qinghe.scheduler import run_schedule_tick  # noqa: E402


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: _r6_schedule_tick.py <app_db_path> <utc_instant>", file=sys.stderr)
        return 2
    db_path, instant = sys.argv[1], sys.argv[2]
    result = run_schedule_tick(db_path, instant)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

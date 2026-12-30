"""第28天运行期巡检：接入质控来报、生成告警通知、投递与失败重试。

人工投放目录是接口外的数据入口；每个 <event_id>[_|.|-后缀].csv 都是独立
批次。同一事件、文件内容的重复投放由导入器的 (source_name, raw_sha256)
约束幂等；新内容只追加新批次，不改历史黄金数据。
"""
from __future__ import annotations

import logging
import threading
from contextlib import closing
from pathlib import Path

from .notifications import dispatch_notifications, ensure_alert_notifications
from .warnings import ensure_warning_notifications
from .settings import Settings
from .storage import connect, import_golden_event

LOGGER = logging.getLogger("qinghe.operations")


class OperationsWorker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.inbox_dir = settings.operations_inbox_dir or (Path(settings.app_db_path).parent / "inbox")
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._seen: dict[str, tuple[int, int]] = {}
        self._ignored: set[str] = set()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self._stop.clear()
        self._wake.clear()
        self._thread = threading.Thread(target=self._run, name="qinghe-operations-worker", daemon=True)
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as exc:  # 运维线程不可因单个坏文件或网络异常退出
                LOGGER.error("operations cycle failed: %s: %s", type(exc).__name__, str(exc)[:160])
            self._wake.wait(timeout=self.settings.operations_poll_interval_seconds)
            self._wake.clear()

    def _event_for_file(self, name: str, event_ids: list[str]) -> str | None:
        for event_id in sorted(event_ids, key=len, reverse=True):
            if name == event_id or (name.startswith(event_id) and name[len(event_id)] in "._-"):
                return event_id
        return None

    def _scan_inbox(self) -> int:
        if not self.inbox_dir.is_dir():
            self.inbox_dir.mkdir(parents=True, exist_ok=True)
        with closing(connect(self.settings.app_db_path)) as conn:
            event_ids = [row["event_id"] for row in conn.execute("SELECT event_id FROM events ORDER BY event_id")]
        present: set[str] = set()
        results = 0
        for path in sorted(self.inbox_dir.iterdir(), key=lambda item: item.name):
            # 根目录只接受普通 CSV；processed/ 等子目录不属于来报入口。
            if path.name.startswith(".") or path.suffix.lower() != ".csv" or not path.is_file():
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            name = path.name
            present.add(name)
            fingerprint = (stat.st_mtime_ns, stat.st_size)
            if self._seen.get(name) == fingerprint:
                continue
            if name in self._ignored:
                continue
            event_id = self._event_for_file(name, event_ids)
            if event_id is None:
                self._ignored.add(name)
                LOGGER.warning("ignored QC inbox file without known event prefix: %r", name)
                continue
            try:
                result = import_golden_event(
                    event_id, db_path=self.settings.app_db_path, imported_by="qc-inbox", csv_path=path,
                    source_name=f"inbox/{event_id}",
                )
                self._seen[name] = fingerprint
                results += 0 if result.reused else 1
                LOGGER.info(
                    "QC inbox file %r -> batch %s alerts=%d reused=%s",
                    name, result.batch_id, len(result.alerts), result.reused,
                )
            except Exception as exc:
                # 输入文件保持原样供人工修复；仅记录异常类型，不伪造导入成功。
                LOGGER.error("QC inbox file %r rejected: %s", name, type(exc).__name__)
        for old in list(self._seen):
            if old not in present:
                self._seen.pop(old, None)
        self._ignored.intersection_update(present)
        return results

    def run_once(self) -> dict[str, int]:
        imported = self._scan_inbox()
        ensure_alert_notifications(str(self.settings.app_db_path))
        ensure_warning_notifications(str(self.settings.app_db_path))
        dispatched = dispatch_notifications(self.settings)
        return {"imported": imported, **dispatched}

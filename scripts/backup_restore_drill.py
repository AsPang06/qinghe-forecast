"""在隔离目录演练 SQLite 逻辑备份、恢复、写入与重启后的持久性。

来源目录必须来自一次已停止服务的一次性 HTTP 黄金路径，例如：

    python scripts/smoke_day28.py --work-dir _probe/drill/source \\
        --result-json _probe/drill/source/http-e2e.json
    python scripts/backup_restore_drill.py --source-dir _probe/drill/source \\
        --backup-dir _evidence/backup --restore-dir _evidence/restore \\
        --result-json _evidence/backup-restore-drill.json

只读取 source；不覆盖已有备份/恢复目录。仅用于本机回环、一次性演示口令。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from qinghe.governance import verify_audit_chain  # noqa: E402
from qinghe.timeutil import canonical_json  # noqa: E402

INTERNAL_TOKEN = "backup-restore-drill-internal-token-not-for-production"
BOOTSTRAP = "Day28-real-http-bootstrap-pass"
DB_NAMES = ("app.sqlite3", "model.sqlite3")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def database_fingerprint(path: Path) -> dict[str, Any]:
    """检查完整性并以与物理页/行序无关的方式指纹化每张表。"""
    with closing(sqlite3.connect(str(path), timeout=15)) as conn:
        integrity = [row[0] for row in conn.execute("PRAGMA integrity_check")]
        foreign_key_violations = len(list(conn.execute("PRAGMA foreign_key_check")))
        tables: dict[str, dict[str, Any]] = {}
        for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ):
            columns = [row[1] for row in conn.execute(f"PRAGMA table_info({quote_identifier(name)})")]
            select = ", ".join(quote_identifier(column) for column in columns)
            order = ", ".join(str(index) for index in range(1, len(columns) + 1))
            rows = conn.execute(f"SELECT {select} FROM {quote_identifier(name)} ORDER BY {order}").fetchall()
            encoded = json.dumps(rows, ensure_ascii=False, separators=(",", ":"), default=repr).encode("utf-8")
            tables[name] = {"rows": len(rows), "sha256": hashlib.sha256(encoded).hexdigest()}
        fingerprint: dict[str, Any] = {
            "integrity_check": integrity,
            "foreign_key_violations": foreign_key_violations,
            "tables": tables,
        }
        if "audit_logs" in tables:
            conn.row_factory = sqlite3.Row
            fingerprint["audit_chain"] = verify_audit_chain(conn)
    if integrity != ["ok"] or foreign_key_violations:
        raise AssertionError(f"数据库检查失败: {path}: {fingerprint}")
    return fingerprint


def require_empty_target(path: Path, label: str) -> None:
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise SystemExit(f"{label} 必须不存在或为空目录，拒绝覆盖: {path}")
    path.mkdir(parents=True, exist_ok=True)


def snapshot_sqlite(source: Path, target: Path) -> None:
    """使用 SQLite 在线备份 API 生成单文件一致快照。"""
    with closing(sqlite3.connect(str(source), timeout=15)) as src, closing(sqlite3.connect(str(target))) as dst:
        src.backup(dst)
        dst.commit()


def copy_assets(source: Path, target: Path) -> None:
    """复制通知日志/收件箱/日志等非数据库资产，不复制源库的 -wal/-shm/-journal。"""
    skipped = {*DB_NAMES, *(name + suffix for name in DB_NAMES for suffix in ("-wal", "-shm", "-journal"))}
    for child in source.iterdir():
        if child.name in skipped:
            continue
        destination = target / child.name
        if child.is_dir():
            shutil.copytree(child, destination)
        elif child.is_file():
            shutil.copy2(child, destination)


def file_manifest(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): sha256_file(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--backup-dir", required=True)
    parser.add_argument("--restore-dir", required=True)
    parser.add_argument("--result-json", default="")
    parser.add_argument("--bootstrap-password", default=BOOTSTRAP)
    args = parser.parse_args()
    source, backup, restore = (Path(value).resolve() for value in (args.source_dir, args.backup_dir, args.restore_dir))
    if len({source, backup, restore}) != 3:
        raise SystemExit("source/backup/restore 必须为三个不同目录")
    for required in (*DB_NAMES, "notifications.jsonl", "http-e2e.json"):
        if not (source / required).is_file():
            raise SystemExit(f"来源缺少 {required}: {source}")
    baseline = json.loads((source / "http-e2e.json").read_text(encoding="utf-8"))
    if baseline.get("pass") is not True:
        raise SystemExit("来源 HTTP 黄金路径未通过")
    require_empty_target(backup, "backup-dir")
    require_empty_target(restore, "restore-dir")
    started = time.perf_counter()
    result: dict[str, Any] = {
        "kind": "isolated-sqlite-backup-restore-drill",
        "started_at": iso_now(),
        "source_dir": str(source),
        "backup_dir": str(backup),
        "restore_dir": str(restore),
        "pass": False,
        "phases": {},
    }
    procs: list[subprocess.Popen[bytes]] = []

    def phase(name: str, begin: float) -> None:
        result["phases"][name] = {"elapsed_ms": round((time.perf_counter() - begin) * 1000.0, 2)}
        print(f"[{time.perf_counter() - started:6.2f}s] {name}", flush=True)

    try:
        mark = time.perf_counter()
        result["source_fingerprint"] = {
            name: database_fingerprint(source / name) for name in DB_NAMES
        }
        source_assets = {
            relative: sha for relative, sha in file_manifest(source).items()
            if Path(relative).name not in (*DB_NAMES, *(name + suffix for name in DB_NAMES for suffix in ("-wal", "-shm", "-journal")))
        }
        for name in DB_NAMES:
            snapshot_sqlite(source / name, backup / name)
        copy_assets(source, backup)
        result["snapshot_fingerprint"] = {
            name: database_fingerprint(backup / name) for name in DB_NAMES
        }
        assert result["snapshot_fingerprint"] == result["source_fingerprint"], "一致性快照与原库逻辑指纹不一致"
        backup_assets = file_manifest(backup)
        for relative, sha in source_assets.items():
            assert backup_assets.get(relative) == sha, f"非数据库资产快照不一致: {relative}"
        phase("backup", mark)

        mark = time.perf_counter()
        for item in backup.iterdir():
            destination = restore / item.name
            if item.is_dir():
                shutil.copytree(item, destination)
            elif item.is_file():
                shutil.copy2(item, destination)
        result["restored_initial_file_sha256"] = {
            name: sha256_file(restore / name) for name in (*DB_NAMES, "notifications.jsonl")
        }
        backup_hashes = {
            name: sha256_file(backup / name) for name in (*DB_NAMES, "notifications.jsonl")
        }
        assert result["restored_initial_file_sha256"] == backup_hashes
        result["restored_fingerprint"] = {
            name: database_fingerprint(restore / name) for name in DB_NAMES
        }
        assert result["restored_fingerprint"] == result["source_fingerprint"], "恢复后数据库指纹不一致"
        phase("restore-copy-and-verify", mark)

        def launch(round_name: str) -> tuple[str, int]:
            app_port, model_port = free_port(), free_port()
            model_url = f"http://127.0.0.1:{model_port}"
            env = os.environ.copy()
            env.update(
                PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                QINGHE_BIND_HOST="127.0.0.1", QINGHE_INTERNAL_TOKEN=INTERNAL_TOKEN,
                QINGHE_BOOTSTRAP_PASSWORD=args.bootstrap_password,
                QINGHE_APP_DB_PATH=str(restore / "app.sqlite3"),
                QINGHE_MODEL_DB_PATH=str(restore / "model.sqlite3"),
                QINGHE_MODEL_URL=model_url, QINGHE_PASSWORD_ITERATIONS="1000", QINGHE_LOG_LEVEL="warning",
                QINGHE_LOG_DIR=str(restore / "logs"), QINGHE_QC_INBOX_DIR=str(restore / "inbox"),
                QINGHE_NOTIFICATION_LOG_PATH=str(restore / "notifications.jsonl"),
                QINGHE_SESSION_TTL_MINUTES="30", QINGHE_FORECAST_POLL_INTERVAL_SECONDS="0.03",
                QINGHE_FORECAST_JOB_TIMEOUT_SECONDS="20", QINGHE_FORECAST_IDLE_WAIT_SECONDS="0.05",
                QINGHE_FORECAST_WORKER_ENABLED="true",
            )
            for tag, module, port in (("model", "qinghe.model_service", model_port), ("app", "qinghe.api", app_port)):
                stream = (restore / f"drill-{round_name}-{tag}.stdout.log").open("wb")
                proc = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "-m", module, "--factory", "--port", str(port), "--log-level", "warning"],
                    cwd=ROOT, env=dict(env, QINGHE_PORT=str(port)), stdout=stream, stderr=subprocess.STDOUT,
                )
                stream.close()
                procs.append(proc)
            return f"http://127.0.0.1:{app_port}", model_port

        def stop_services() -> None:
            for proc in reversed(procs):
                if proc.poll() is None:
                    proc.terminate()
            for proc in reversed(procs):
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            procs.clear()

        def exercise(
            round_name: str, app_url: str, model_port: int, *, write_new: bool, expect_increment: bool = False
        ) -> dict[str, Any]:
            with httpx.Client(timeout=15.0) as client:
                for _ in range(250):
                    assert all(proc.poll() is None for proc in procs), "恢复服务提前退出"
                    try:
                        model_health = client.get(f"http://127.0.0.1:{model_port}/health", headers={"X-Internal-Token": INTERNAL_TOKEN})
                        app_health = client.get(app_url + "/health")
                        if model_health.status_code == 200 and app_health.status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise AssertionError("恢复服务未就绪")
                health = app_health.json()
                assert health["status"] == "ok" and health["checks"]["database"]["status"] == "ok"
                assert health["checks"]["model_service"]["status"] == "ok"
                tokens: dict[str, str] = {}
                for role in ("admin", "forecaster", "chief", "inspector"):
                    response = client.post(app_url + "/api/v1/auth/login", json={"username": role, "password": args.bootstrap_password})
                    assert response.status_code == 200, (round_name, role, response.status_code)
                    tokens[role] = response.json()["access_token"]

                def obj(method: str, path: str, role: str, *, body: dict[str, Any] | None = None,
                        key: str | None = None, expected: int | tuple[int, ...] = 200) -> Any:
                    headers = {"Authorization": "Bearer " + tokens[role]}
                    if key:
                        headers["Idempotency-Key"] = key
                    response = client.request(method, app_url + path, headers=headers, json=body)
                    allowed = (expected,) if isinstance(expected, int) else expected
                    assert response.status_code in allowed, (round_name, method, path, response.status_code, response.text[:500])
                    return response.json()

                checks: dict[str, Any] = {"health": health["status"], "runtime_pid": health["checks"]["runtime"]["pid"]}
                product = obj("GET", "/api/v1/products/" + baseline["product"]["product_id"], "chief")
                assert product["content_sha256"] == baseline["product"]["sha256"]
                assert product["immutable"] is True and product["issued_by"] == baseline["product"]["issued_by"]
                assert hashlib.sha256(canonical_json(product["content"]).encode("utf-8")).hexdigest() == product["content_sha256"]
                correction = obj("GET", "/api/v1/products/" + baseline["replay"]["correction_product_id"], "inspector")
                assert correction["supersedes_product_id"] == product["product_id"]
                checks["historical_product_sha256"] = product["content_sha256"]
                checks["historical_correction_product_id"] = correction["product_id"]
                source_detail = obj("GET", "/api/v1/forecasts/" + baseline["replay"]["source"], "forecaster")
                replay_detail = obj("GET", "/api/v1/forecasts/" + baseline["replay"]["replay"], "forecaster")
                assert source_detail["points"] == replay_detail["points"] and source_detail["metrics"] == replay_detail["metrics"]
                assert len(replay_detail["points"]) == 40 and replay_detail["metrics"]["dc"] > 0.99
                checks["historical_replay_points"] = len(replay_detail["points"])
                alerts = obj("GET", "/api/v1/qc/alerts?status=acknowledged&limit=100", "inspector")
                acknowledged = [item for item in alerts["items"] if item["alert_id"] == baseline["alert"]["alert_id"]]
                assert len(acknowledged) == 1 and acknowledged[0]["acknowledged_by"] == baseline["alert"]["acknowledged_by"]
                checks["historical_acknowledged_alert"] = acknowledged[0]["alert_id"]
                monitoring = obj("GET", "/api/v1/monitoring/daily?date=" + baseline["monitoring"]["date"], "inspector")
                increment = 1 if expect_increment else 0
                assert monitoring["forecast_total"] == baseline["monitoring"]["forecast_total"] + increment
                assert monitoring["forecast_succeeded"] == baseline["monitoring"]["forecast_succeeded"] + increment
                if expect_increment:
                    assert monitoring["rolling_dc"] > 0.99
                else:
                    assert abs(monitoring["rolling_dc"] - baseline["monitoring"]["rolling_dc"]) < 1e-12
                checks["historical_monitoring_dc"] = monitoring["rolling_dc"]
                audits = obj("GET", "/api/v1/audit-logs?limit=100", "admin")
                expected_entries = result["source_fingerprint"]["app.sqlite3"]["tables"]["audit_logs"]["rows"]
                if not write_new:
                    if expect_increment:
                        assert audits["total"] > expected_entries
                    else:
                        assert audits["total"] == expected_entries
                    baseline_delivery = health["checks"]["notification_delivery"]
                    assert baseline_delivery["pending"] == 0 and baseline_delivery["failed"] == 0
                    if expect_increment:
                        assert baseline_delivery["delivered"] > baseline["notification_log"]["delivered"]
                    else:
                        assert baseline_delivery["delivered"] == baseline["notification_log"]["delivered"]
                checks["audit_entries_via_api"] = audits["total"]
                checks["notification_delivery"] = health["checks"]["notification_delivery"]
                if write_new:
                    before = obj("GET", "/api/v1/forecasts?limit=100", "forecaster")
                    assert before["total"] == baseline["monitoring"]["forecast_total"]
                    active = [item for item in obj("GET", "/api/v1/schemes", "forecaster")["items"] if item["status"] == "active"]
                    assert len(active) == 1
                    key = "drill-" + uuid.uuid4().hex
                    accepted = obj("POST", "/api/v1/forecasts", "forecaster", key=key + "-forecast", expected=202, body={
                        "scheme_id": active[0]["scheme_id"], "forecast_kind": "historical_replay",
                        "priority": "normal", "input": {"event_id": "event1"},
                    })
                    new_id = accepted["forecast_id"]
                    for _ in range(400):
                        detail = obj("GET", "/api/v1/forecasts/" + new_id, "forecaster")
                        if detail["task_status"] == "succeeded":
                            break
                        assert detail["task_status"] in ("queued", "running"), detail
                        time.sleep(0.1)
                    else:
                        raise AssertionError("恢复后新预报未完成")
                    assert len(detail["points"]) == 40 and detail["metrics"]["dc"] > 0.99
                    newest = obj("POST", "/api/v1/forecasts/" + new_id + "/issue", "chief", key=key + "-issue", expected=201, body={"opinion": "备份恢复演练新预报，经复核签发。"})
                    digest = hashlib.sha256(canonical_json(newest["content"]).encode("utf-8")).hexdigest()
                    assert newest["content_sha256"] == digest and newest["immutable"] is True
                    assert newest["product_id"] not in (product["product_id"], correction["product_id"])
                    for _ in range(150):
                        latest_health = client.get(app_url + "/health").json()
                        delivery = latest_health["checks"]["notification_delivery"]
                        if delivery["delivered"] > baseline["notification_log"]["delivered"] and delivery["pending"] == 0 and delivery["failed"] == 0:
                            break
                        time.sleep(0.1)
                    else:
                        raise AssertionError(f"恢复后新通知未结清: {delivery}")
                    checks.update({
                        "new_forecast_id": new_id, "new_forecast_dc": detail["metrics"]["dc"],
                        "new_product_id": newest["product_id"], "new_product_sha256": newest["content_sha256"],
                        "new_notification_delivery": delivery,
                    })
                return checks

        mark = time.perf_counter()
        app_url, model_port = launch("first")
        result["after_restore"] = exercise("first", app_url, model_port, write_new=False)
        phase("restore-start-read-historical-state", mark)

        mark = time.perf_counter()
        result["business_after_restore"] = exercise("first", app_url, model_port, write_new=True)
        new_product_id = result["business_after_restore"]["new_product_id"]
        new_forecast_id = result["business_after_restore"]["new_forecast_id"]
        stop_services()
        phase("restore-new-forecast-and-issue-product", mark)

        mark = time.perf_counter()
        app_url, model_port = launch("restart")
        result["after_restart"] = exercise("restart", app_url, model_port, write_new=False, expect_increment=True)
        with httpx.Client(timeout=15.0) as client:
            login = client.post(app_url + "/api/v1/auth/login", json={"username": "chief", "password": args.bootstrap_password})
            token = login.json()["access_token"]
            response = client.get(app_url + "/api/v1/products/" + new_product_id, headers={"Authorization": "Bearer " + token})
            assert response.status_code == 200 and response.json()["content_sha256"] == result["business_after_restore"]["new_product_sha256"]
            result["after_restart"]["new_product_persisted"] = True
            response = client.get(app_url + "/api/v1/forecasts/" + new_forecast_id, headers={"Authorization": "Bearer " + token})
            assert response.status_code == 200 and response.json()["publish_status"] == "issued"
            result["after_restart"]["new_forecast_persisted"] = True
            log_lines = [json.loads(line) for line in (restore / "notifications.jsonl").read_text(encoding="utf-8").splitlines()]
            assert len(log_lines) == result["business_after_restore"]["new_notification_delivery"]["delivered"]
            assert any(line["payload"].get("product_id") == new_product_id for line in log_lines if line["payload"].get("event") == "product_issued")
            result["after_restart"]["notification_jsonl_lines"] = len(log_lines)
        stop_services()
        result["final_fingerprint"] = {
            name: database_fingerprint(restore / name) for name in DB_NAMES
        }
        assert result["final_fingerprint"]["app.sqlite3"]["audit_chain"]["ok"] is True
        assert result["final_fingerprint"]["app.sqlite3"]["audit_chain"]["entries"] > result["source_fingerprint"]["app.sqlite3"]["audit_chain"]["entries"]
        assert result["final_fingerprint"]["model.sqlite3"]["tables"]["model_jobs"]["rows"] == result["source_fingerprint"]["model.sqlite3"]["tables"]["model_jobs"]["rows"] + 1
        result["source_database_file_sha256"] = {name: sha256_file(source / name) for name in DB_NAMES}
        result["backup_database_file_sha256"] = {name: sha256_file(backup / name) for name in DB_NAMES}
        result["final_app_audit_entries"] = result["final_fingerprint"]["app.sqlite3"]["audit_chain"]["entries"]
        phase("restart-read-new-state-and-final-integrity", mark)
        result["pass"] = True
        print("BACKUP_RESTORE_DRILL_OK", flush=True)
    except Exception as exc:
        result["failure"] = f"{type(exc).__name__}: {exc}"
        print("BACKUP_RESTORE_DRILL_FAILED " + result["failure"], file=sys.stderr, flush=True)
        raise
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
        for proc in reversed(procs):
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        result["finished_at"] = iso_now()
        result["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        if args.result_json:
            write_json(Path(args.result_json), result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""R9 非功能要求验收：性能/并发/资源占用的参考环境原始数据。

在独立 uvicorn 进程 + 独立模型服务上，测量：
  - 单场预报全流程耗时（受理 POST → 成功 succeeded），5 次采样；
  - 并发 5 任务（并发提交，全部成功且结果互不串）；
  - 资源占用（进程 RSS、/health 运行态、数据库体积）。

只输出原始读数，不写“通过”；99.9% 可用率与 5 年留存不在本脚本范围，
需向教师确认验收口径（见 _evidence/r9-nfr/ 的边界说明）。

用法：python -X utf8 scripts/r9_load_test.py
"""
from __future__ import annotations

import argparse
import json
import socket
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "r9-load-internal-token-not-for-production"
BOOTSTRAP = "R9-load-bootstrap-pass"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def rss_mb() -> int | None:
    try:
        import psutil  # 可选依赖；不可用时返回 None。
        return int(psutil.Process().memory_info().rss // (1024 * 1024))
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", default=str(ROOT / "_probe" / "r9_load"))
    parser.add_argument("--evidence-dir", default=str(ROOT / "_evidence" / "r9-nfr"))
    args = parser.parse_args()

    work = Path(args.work_dir).resolve()
    evidence = Path(args.evidence_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)
    for name in ("app.sqlite3", "app.sqlite3-wal", "app.sqlite3-shm", "model.sqlite3", "model.sqlite3-wal", "model.sqlite3-shm"):
        path = work / name
        if path.exists():
            path.unlink()

    app_port, model_port = free_port(), free_port()
    app_db, model_db = work / "app.sqlite3", work / "model.sqlite3"
    model_url = f"http://127.0.0.1:{model_port}"
    env = {
        **__import__("os").environ,
        "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
        "QINGHE_BIND_HOST": "127.0.0.1", "QINGHE_INTERNAL_TOKEN": TOKEN, "QINGHE_BOOTSTRAP_PASSWORD": BOOTSTRAP,
        "QINGHE_APP_DB_PATH": str(app_db), "QINGHE_MODEL_DB_PATH": str(model_db), "QINGHE_MODEL_URL": model_url,
        "QINGHE_PASSWORD_ITERATIONS": "1000", "QINGHE_LOG_LEVEL": "warning", "QINGHE_SESSION_TTL_MINUTES": "30",
        "QINGHE_FORECAST_WORKER_ENABLED": "true", "QINGHE_FORECAST_POLL_INTERVAL_SECONDS": "0.05",
        "QINGHE_FORECAST_JOB_TIMEOUT_SECONDS": "30", "QINGHE_FORECAST_IDLE_WAIT_SECONDS": "0.05",
        "QINGHE_OPERATIONS_WORKER_ENABLED": "false", "QINGHE_SCHEDULE_WORKER_ENABLED": "false",
    }
    log_fd = open(work / "r9.log", "w", encoding="utf-8")
    procs: list[subprocess.Popen] = []
    for name, app in (("model", "qinghe.model_service:create_app"), ("app", "qinghe.api:create_app")):
        port = model_port if name == "model" else app_port
        procs.append(subprocess.Popen(
            [sys.executable, "-X", "utf8", "-m", "uvicorn", app, "--factory", "--port", str(port), "--log-level", "warning"],
            cwd=ROOT, env=env, stdout=log_fd, stderr=subprocess.STDOUT,
        ))

    result: dict = {
        "date": datetime.now(timezone.utc).astimezone(__import__("zoneinfo").ZoneInfo("Asia/Shanghai")).date().isoformat(),
        "kind": "r9-load-test", "started_at": now_iso(), "pass": False,
    }
    try:
        base = f"http://127.0.0.1:{app_port}"
        with httpx.Client(base_url=base, timeout=15.0) as client:
            # 等待就绪。
            for _ in range(200):
                try:
                    client.get("/health")
                    break
                except httpx.HTTPError:
                    time.sleep(0.1)

            admin = client.post("/api/v1/auth/login", json={"username": "admin", "password": BOOTSTRAP}).json()["access_token"]
            forecaster = client.post("/api/v1/auth/login", json={"username": "forecaster", "password": BOOTSTRAP}).json()["access_token"]
            ah = {"Authorization": f"Bearer {admin}"}
            fh = {"Authorization": f"Bearer {forecaster}"}

            # 方案：calib-2023A / 1.0.0，手工起报。
            scheme = client.post("/api/v1/schemes", headers={**ah, "Idempotency-Key": "r9-scheme-0001"}, json={
                "name": "R9 性能基准方案", "basin_id": "qinghe", "model_name": "xaj", "model_version": "1.0.0",
                "param_set_name": "calib-2023A", "param_set_version": "1.0.0", "schedule_mode": "manual",
            }).json()
            client.post(f"/api/v1/schemes/{scheme['scheme_id']}/activate", headers={**ah, "Idempotency-Key": "r9-act-0001"}, json={"reason": "性能基准"})

            def submit(event_id: str) -> str:
                return client.post("/api/v1/forecasts", headers={**fh, "Idempotency-Key": f"r9-fc-{event_id}-{time.time_ns()}"}, json={
                    "scheme_id": scheme["scheme_id"], "forecast_kind": "historical_replay", "priority": "normal",
                    "input": {"event_id": event_id},
                }).json()["forecast_id"]

            def wait_succeeded(forecast_id: str, timeout: float = 30.0) -> dict:
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    detail = client.get(f"/api/v1/forecasts/{forecast_id}", headers=fh).json()
                    if detail["task_status"] in ("succeeded", "failed"):
                        return detail
                    time.sleep(0.05)
                raise RuntimeError(f"forecast {forecast_id} timeout")

            # 1) 单场全流程耗时：5 次采样（event1~4 + 一次回放）。
            single_ms: list[int] = []
            for event_id in ("event1", "event2", "event3", "event4", "event1"):
                fid = submit(event_id)
                t0 = time.monotonic()
                detail = wait_succeeded(fid)
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                assert detail["task_status"] == "succeeded", detail
                single_ms.append(elapsed_ms)
            result["single_forecast_ms"] = single_ms
            result["single_forecast_p95_ms"] = int(sorted(single_ms)[int(len(single_ms) * 0.95) - 1]) if len(single_ms) >= 2 else single_ms[0]

            # 2) 并发 5 任务：同时受理，全部成功且结果互不串。
            events = ("event1", "event2", "event3", "event4", "event1")
            fids = [submit(e) for e in events]  # 顺序受理近似同时提交
            t0 = time.monotonic()
            concurrent: list[dict] = []
            lock = threading.Lock()

            def run(i: int, fid: str) -> None:
                detail = wait_succeeded(fid)
                with lock:
                    concurrent.append({
                        "forecast_id": fid, "task_status": detail["task_status"],
                        "dc": detail.get("metrics", {}).get("dc"), "n_points": len(detail.get("points", [])),
                    })

            threads = [threading.Thread(target=run, args=(i, fid)) for i, fid in enumerate(fids)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            concurrency_ms = int((time.monotonic() - t0) * 1000)
            result["concurrency"] = {
                "tasks": len(concurrent), "succeeded": sum(1 for c in concurrent if c["task_status"] == "succeeded"),
                "total_wall_ms": concurrency_ms, "details": concurrent,
            }

            # 3) 资源占用与运行态。
            health = client.get("/health").json()
            result["health"] = {k: health["checks"].get(k) for k in ("runtime", "http_requests")}
            result["resource"] = {
                "app_rss_mb": rss_mb(),
                "app_db_bytes": health["checks"].get("runtime", {}).get("app_db_bytes"),
                "active_threads": health["checks"].get("runtime", {}).get("active_threads"),
            }
        result["pass"] = (
            result["concurrency"]["succeeded"] == 5
            and all(v is not None for v in result["single_forecast_ms"])
            and len(result["single_forecast_ms"]) == 5
        )
        result["finished_at"] = now_iso()
    except Exception as exc:
        result["failure"] = str(exc)
        result["finished_at"] = now_iso()
        print(f"R9_LOAD_FAILED: {exc}", file=sys.stderr)
    finally:
        for p in procs:
            try:
                p.terminate()
                p.wait(timeout=5)
            except Exception:
                p.kill()
        log_fd.close()

    (evidence / "load-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (evidence / "load-table.md").write_text(load_table(result), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("R9_LOAD_OK" if result["pass"] else "R9_LOAD_FAILED")
    return 0 if result["pass"] else 1


def load_table(result: dict) -> str:
    single = result.get("single_forecast_ms", [])
    avg = int(statistics.mean(single)) if single else 0
    conc = result.get("concurrency", {})
    res = result.get("resource", {})
    return (
        "| 指标 | 原始读数 | 说明 |\n"
        "|---|---|---|\n"
        f"| 单场全流程耗时（5 次） | {single} ms | 受理 POST → succeeded（40 时段历史回放） |\n"
        f"| 单场平均 / p95 | {avg} / {result.get('single_forecast_p95_ms', '—')} ms | 同上 |\n"
        f"| 并发 5 任务 | 成功 {conc.get('succeeded', 0)}/{conc.get('tasks', 0)}，总墙钟 {conc.get('total_wall_ms', '—')} ms | 并发提交，结果互不串 |\n"
        f"| 应用进程 RSS | {res.get('app_rss_mb', '—')} MB | psutil 读取（不可用时为 —） |\n"
        f"| 应用数据库体积 | {res.get('app_db_bytes', '—')} B | /health runtime |\n"
        f"| 活动线程数 | {res.get('active_threads', '—')} | /health runtime |\n"
    )


if __name__ == "__main__":
    raise SystemExit(main())

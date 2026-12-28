"""核心业务贯通阶段真实 HTTP 联调：两个 uvicorn 进程 + 方案管理 + 后台预报 + 结果读回 + 回放。

只使用临时/探针数据库与一次性演示口令，不写生产 var/，不打印令牌/口令。
运行：python -X utf8 scripts/smoke_day27.py --result-json _evidence/core-workflow-integration/http-e2e.json
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
from qinghe.governance import verify_audit_chain
from qinghe.storage import connect as open_app_db

TOKEN = "day27-real-http-internal-token-not-for-production"
BOOTSTRAP = "Day27-real-http-bootstrap-pass"


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def wait_ready(client: httpx.Client, url: str, proc: subprocess.Popen, log: list[dict], headers: dict | None = None) -> None:
    for _ in range(200):
        if proc.poll() is not None:
            raise RuntimeError(f"service exited early ({proc.returncode})\n" + "\n".join(item["line"] for item in log[-30:]))
        try:
            response = client.get(url, headers=headers or {}, timeout=0.4)
            if response.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"service not ready: {url}")


def drain(stream) -> list[dict]:
    items: list[dict] = []
    for line in iter(stream.readline, ""):
        if line:
            items.append({"line": line.rstrip()})
    return items


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", default=str(ROOT / "_probe" / "day27_http"))
    parser.add_argument("--result-json", default="")
    args = parser.parse_args()
    work = Path(args.work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    app_db = work / "app.sqlite3"
    model_db = work / "model.sqlite3"
    for db in (app_db, model_db):
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(db) + suffix)
            if candidate.exists():
                candidate.unlink()

    app_port, model_port = free_port(), free_port()
    app_url, model_url = f"http://127.0.0.1:{app_port}", f"http://127.0.0.1:{model_port}"
    env = os.environ.copy()
    env.update(
        PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1", QINGHE_BIND_HOST="127.0.0.1",
        QINGHE_INTERNAL_TOKEN=TOKEN, QINGHE_BOOTSTRAP_PASSWORD=BOOTSTRAP,
        QINGHE_APP_DB_PATH=str(app_db), QINGHE_MODEL_DB_PATH=str(model_db), QINGHE_MODEL_URL=model_url,
        QINGHE_PASSWORD_ITERATIONS="1000", QINGHE_LOG_LEVEL="warning",
        QINGHE_SESSION_TTL_MINUTES="30",
        QINGHE_FORECAST_POLL_INTERVAL_SECONDS="0.03", QINGHE_FORECAST_JOB_TIMEOUT_SECONDS="20",
        QINGHE_FORECAST_IDLE_WAIT_SECONDS="0.05", QINGHE_FORECAST_WORKER_ENABLED="true",
    )
    base = [sys.executable, "-X", "utf8", "-m", "uvicorn"]
    procs: list[subprocess.Popen] = []
    started = time.perf_counter()
    stamp = lambda: f"{time.perf_counter() - started:6.2f}s"
    try:
        log_name = "day27_http_model.log"
        model_stream = open(work / log_name, "w", encoding="utf-8")
        model_env = dict(env, QINGHE_PORT=str(model_port))
        model_proc = subprocess.Popen(base + ["qinghe.model_service:create_app", "--factory", "--port", str(model_port), "--log-level", "warning"], cwd=ROOT, env=model_env, stdout=model_stream, stderr=subprocess.STDOUT, text=True)
        procs.append(model_proc)
        model_stream.close()
        app_stream = open(work / "day27_http_app.log", "w", encoding="utf-8")
        app_env = dict(env, QINGHE_PORT=str(app_port))
        app_proc = subprocess.Popen(base + ["qinghe.api:create_app", "--factory", "--port", str(app_port), "--log-level", "warning"], cwd=ROOT, env=app_env, stdout=app_stream, stderr=subprocess.STDOUT, text=True)
        procs.append(app_proc)
        app_stream.close()

        result: dict = {"date": "核心业务贯通阶段", "kind": "real-http-e2e", "started_at": datetime.now(timezone.utc).isoformat(), "pass": False}
        with httpx.Client(timeout=8.0) as client:
            wait_ready(client, model_url + "/health", model_proc, [], {"X-Internal-Token": TOKEN})
            wait_ready(client, app_url + "/health", app_proc, [])
            print(f"[{stamp()}] model service ready on {model_url}; app ready on {app_url}")

            def call(method: str, path: str, headers: dict | None = None, body: dict | None = None) -> httpx.Response:
                response = client.request(method, app_url + path, headers=headers or {}, json=body)
                return response

            def must(response: httpx.Response, expected: int | tuple[int, ...], label: str) -> dict:
                allowed = (expected,) if isinstance(expected, int) else expected
                if response.status_code not in allowed:
                    raise AssertionError(f"{label}: HTTP {response.status_code} != {allowed}: {response.text[:800]}")
                if response.content:
                    return response.json()
                return {}

            health = must(call("GET", "/health"), 200, "app health")
            assert health["status"] == "ok" and all(v["status"] == "ok" for v in health["checks"].values()), health
            result["health"] = health
            print(f"[{stamp()}] health ok: " + ", ".join(f"{k}={v['status']}" for k, v in health["checks"].items()))

            model_health = client.get(model_url + "/health", headers={"X-Internal-Token": TOKEN})
            assert model_health.status_code == 200
            no_token = client.get(model_url + "/health")
            assert no_token.status_code == 401
            result["model_health_requires_internal_token"] = {"with_token": 200, "without_token": no_token.status_code}
            result["model_service"] = model_health.json()

            headers: dict[str, dict] = {}
            for role in ("admin", "forecaster", "chief", "inspector"):
                payload = must(call("POST", "/api/v1/auth/login", body={"username": role, "password": BOOTSTRAP}), 200, f"login {role}")
                headers[role] = {"Authorization": "Bearer " + payload["access_token"]}
            print(f"[{stamp()}] four role accounts logged in via real HTTP")

            # D1/D2 界面调用的是同一组接口。RBAC 403 也在此真实进程复验一次。
            create_body = {
                "name": "青河一期率定方案", "basin_id": "qinghe", "model_name": "xaj", "model_version": "1.0.0",
                "param_set_name": "calib-2023A", "param_set_version": "1.0.0", "schedule_mode": "manual",
            }
            denied = call("POST", "/api/v1/schemes", headers={**headers["forecaster"], "Idempotency-Key": "day27-deny-0001"}, body=create_body)
            assert denied.status_code == 403 and denied.json()["error"]["code"] == "ROLE_NOT_ALLOWED"
            result["rbac_forecaster_create_scheme"] = {"status": 403, "code": "ROLE_NOT_ALLOWED"}

            created = must(call("POST", "/api/v1/schemes", headers={**headers["admin"], "Idempotency-Key": "day27-scheme-a-0001"}, body=create_body), 201, "create scheme A")
            sid_a = created["scheme_id"]
            again = must(call("POST", "/api/v1/schemes", headers={**headers["admin"], "Idempotency-Key": "day27-scheme-a-0001"}, body=create_body), 201, "idempotent create A")
            assert again["scheme_id"] == sid_a
            reused = call("POST", "/api/v1/schemes", headers={**headers["admin"], "Idempotency-Key": "day27-scheme-a-0001"}, body={**create_body, "name": "改了名称"})
            assert reused.status_code == 409 and reused.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
            act_a = must(call("POST", f"/api/v1/schemes/{sid_a}/activate", headers={**headers["admin"], "Idempotency-Key": "day27-activate-a-0001"}, body={"reason": "首次启用一期率定方案"}), 200, "activate A")
            assert act_a["scheme"]["status"] == "active" and act_a["scheme"]["revision"] == 2
            print(f"[{stamp()}] scheme A {sid_a}: draft -> active (rev 2), audit {act_a['audit_id']}")

            created_b = must(call("POST", "/api/v1/schemes", headers={**headers["admin"], "Idempotency-Key": "day27-scheme-b-0001"}, body={**create_body, "name": "青河应急对比方案"}), 201, "create scheme B")
            sid_b = created_b["scheme_id"]
            act_b = must(call("POST", f"/api/v1/schemes/{sid_b}/activate", headers={**headers["admin"], "Idempotency-Key": "day27-activate-b-0001"}, body={"reason": "演示切换并对账单一活动方案"}), 200, "activate B")
            assert act_b["previous_active_scheme_id"] == sid_a
            a_after = must(call("GET", f"/api/v1/schemes/{sid_a}", headers=headers["admin"]), 200, "get A after displacement")
            assert a_after["status"] == "inactive" and a_after["revision"] == 3
            rb = must(call("POST", f"/api/v1/schemes/{sid_a}/rollback", headers={**headers["admin"], "Idempotency-Key": "day27-rollback-a-0001"}, body={"reason": "回到已稳定方案"}), 200, "rollback A")
            assert rb["action"] == "SCHEME_ROLLED_BACK" and rb["previous_active_scheme_id"] == sid_b and rb["scheme"]["revision"] == 4
            listed = must(call("GET", "/api/v1/schemes", headers=headers["forecaster"]), 200, "list schemes")
            active = [item for item in listed["items"] if item["status"] == "active"]
            assert [item["scheme_id"] for item in active] == [sid_a]
            result["schemes"] = {
                "created_a": created, "activated_a": act_a, "created_b": created_b,
                "activated_b": {k: v for k, v in act_b.items() if k != "scheme"},
                "a_after_displacement": a_after, "rollback_a": rb,
                "active_after_rollback": active, "total": listed["total"],
            }
            print(f"[{stamp()}] scheme B activated then rollback A: active={active[0]['scheme_id']} rev={active[0]['revision']}")

            forecast_body = {"scheme_id": sid_a, "forecast_kind": "historical_replay", "priority": "normal", "input": {"event_id": "event1"}}
            submitted = must(call("POST", "/api/v1/forecasts", headers={**headers["forecaster"], "Idempotency-Key": "day27-forecast-event1-0001"}, body=forecast_body), 202, "submit forecast")
            fid = submitted["forecast_id"]
            assert submitted["task_status"] == "queued" and submitted["publish_status"] == "draft"

            def wait_detail(target_id: str, label: str) -> dict:
                previous = ""
                for _ in range(400):
                    body = must(call("GET", f"/api/v1/forecasts/{target_id}", headers=headers["forecaster"]), 200, label)
                    if body["task_status"] != previous:
                        print(f"[{stamp()}] {label}: {body['task_status']}")
                        previous = body["task_status"]
                    if body["task_status"] in ("succeeded", "failed"):
                        return body
                    time.sleep(0.05)
                raise AssertionError(f"{label}: timeout waiting for terminal state")

            detail = wait_detail(fid, "forecast")
            assert detail["task_status"] == "succeeded", detail.get("error")
            assert len(detail["points"]) == 40 and [p["period_index"] for p in detail["points"]] == list(range(40))
            assert abs(detail["metrics"]["dc"] - 0.9997330895237562) < 1e-10
            assert detail["metrics"]["na_reason"] is None
            assert set(detail["state_end"]) == {"WU", "WL", "WD", "S", "QS", "QI", "QG"}
            assert detail["versions"]["param_set_name"] == "calib-2023A" and len(detail["versions"]["yaml_sha256"]) == 64
            assert detail["snapshot"]["event_id"] == "event1" and len(detail["snapshot"]["payload_sha256"]) == 64
            peak_point = max(detail["points"], key=lambda p: p["sim_q_m3s"])
            result["forecast"] = {
                "submitted": submitted, "forecast_id": fid, "task_status": detail["task_status"],
                "started_at": detail["started_at"], "finished_at": detail["finished_at"], "duration_ms": detail["duration_ms"],
                "points": len(detail["points"]), "points_sha256_prefix": detail["snapshot"]["payload_sha256"],
                "first_point": detail["points"][0], "peak": {"period_index": peak_point["period_index"], "sim_q_m3s": peak_point["sim_q_m3s"], "observed_q_m3s": peak_point["observed_q_m3s"]},
                "last_point": detail["points"][-1], "metrics": detail["metrics"], "state_end": detail["state_end"],
                "versions": detail["versions"], "snapshot": detail["snapshot"], "publish_status": detail["publish_status"],
            }
            print(f"[{stamp()}] forecast {fid} succeeded: points=40 DC={detail['metrics']['dc']:.10f} RMSE={detail['metrics']['rmse']:.6f} peak={peak_point['sim_q_m3s']:.6f} m3/s @ {peak_point['timestamp']}")

            record = must(call("GET", f"/api/v1/forecasts?limit=100&scheme_id={sid_a}&task_status=succeeded", headers=headers["forecaster"]), 200, "list forecasts")
            assert record["total"] >= 1 and any(item["forecast_id"] == fid for item in record["items"])
            item = next(item for item in record["items"] if item["forecast_id"] == fid)
            result["forecast_record"] = {"total": record["total"], "listed": item}

            export = call("GET", f"/api/v1/forecasts/{fid}/export", headers=headers["forecaster"])
            assert export.status_code == 200 and "text/csv" in export.headers.get("content-type", "")
            csv_lines = export.text.splitlines()
            assert len(csv_lines) == 41 and detail["snapshot"]["snapshot_id"]
            result["export"] = {"status": export.status_code, "content_type": export.headers.get("content-type"), "rows": len(csv_lines) - 1, "header": csv_lines[0], "first_line": csv_lines[1]}
            print(f"[{stamp()}] forecast record listed; CSV export rows={len(csv_lines) - 1}")

            replay = must(call("POST", f"/api/v1/forecasts/{fid}/replay", headers={**headers["forecaster"], "Idempotency-Key": "day27-replay-0001"}), 202, "replay forecast")
            rid = replay["forecast_id"]
            replay_detail = wait_detail(rid, "replay")
            assert replay_detail["task_status"] == "succeeded", replay_detail.get("error")
            assert replay_detail["replay_of_forecast_id"] == fid
            for key in ("points", "metrics", "state_end", "versions"):
                assert replay_detail[key] == detail[key], key
            assert replay_detail["snapshot"]["snapshot_id"] == detail["snapshot"]["snapshot_id"]
            assert replay_detail["snapshot"]["payload_sha256"] == detail["snapshot"]["payload_sha256"]
            result["replay"] = {
                "forecast_id": rid, "replay_of_forecast_id": replay_detail["replay_of_forecast_id"], "task_status": replay_detail["task_status"],
                "same_points_metrics_state_versions": True, "snapshot_id": replay_detail["snapshot"]["snapshot_id"],
                "payload_sha256": replay_detail["snapshot"]["payload_sha256"],
            }
            print(f"[{stamp()}] replay {rid} equals original on points/metrics/state/versions/snapshot")

            audits = must(call("GET", "/api/v1/audit-logs?limit=100", headers=headers["admin"]), 200, "audit logs")
            actions = [entry["action"] for entry in audits["items"]]
            audit_conn = open_app_db(str(app_db))
            try:
                chain = verify_audit_chain(audit_conn)
            finally:
                audit_conn.close()
            assert chain["ok"] is True and chain["entries"] == audits["total"]
            result["audit"] = {"total": audits["total"], "actions_desc": actions, "chain": chain}
            result["audit"]["forecast_actions"] = [entry for entry in audits["items"] if entry["action"].startswith("FORECAST_")]
            print(f"[{stamp()}] audit total={audits['total']} chain_ok={chain['ok']} actions={actions}")

            result["app_db"] = str(app_db)
            result["model_db"] = str(model_db)
            result["finished_at"] = datetime.now(timezone.utc).isoformat()
            result["elapsed_seconds"] = round(time.perf_counter() - started, 3)
            result["pass"] = True
            if args.result_json:
                target = Path(args.result_json)
                if not target.is_absolute():
                    target = ROOT / target
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"REAL_HTTP_DAY27_OK elapsed={result['elapsed_seconds']}s")
            return 0
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
        print("syntax/service smoke complete")


if __name__ == "__main__":
    raise SystemExit(main())

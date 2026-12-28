"""阶段 28 真实 HTTP 黄金路径：两个独立 uvicorn 进程，或已运行的 Compose 服务。

本脚本只用一次性演示库/口令，不读生产库、不输出访问令牌或口令。
运行：python -X utf8 scripts/smoke_day28.py --result-json _evidence/business-control-and-issuance/http-e2e.json
容器：python -X utf8 scripts/smoke_day28.py --base-url http://127.0.0.1:8000 --bootstrap-password <口令> --key-prefix compose-e2e- --result-json _evidence/model-service-containerization/container-http-e2e.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from qinghe.timeutil import canonical_json  # noqa: E402

TOKEN = "day28-real-http-internal-token-not-for-production"
BOOTSTRAP = "Day28-real-http-bootstrap-pass"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", default=str(ROOT / "_probe" / "day28_http"))
    parser.add_argument("--result-json", default="")
    parser.add_argument("--base-url", default="", help="已有真实服务地址；省略则自行启动两个独立 uvicorn 进程")
    parser.add_argument("--bootstrap-password", default=BOOTSTRAP, help="仅用于登录一次性演示账号，不写入结果")
    parser.add_argument("--key-prefix", default="day28-", help="幂等键前缀；对已有数据卷可用独立前缀避免碰撞")
    args = parser.parse_args()
    existing_url = args.base_url.rstrip("/")
    work = Path(args.work_dir).resolve()
    if existing_url:
        app_url, model_url, env, base = existing_url, "", {}, []
    else:
        work.mkdir(parents=True, exist_ok=True)
        for name in ("app.sqlite3", "model.sqlite3", "notifications.jsonl"):
            path = work / name
            if path.exists():
                path.unlink()
        app_port, model_port = free_port(), free_port()
        app_url, model_url = f"http://127.0.0.1:{app_port}", f"http://127.0.0.1:{model_port}"
        env = os.environ.copy()
        env.update(
            PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1", PYTHONIOENCODING="utf-8", QINGHE_BIND_HOST="127.0.0.1",
            QINGHE_INTERNAL_TOKEN=TOKEN, QINGHE_BOOTSTRAP_PASSWORD=BOOTSTRAP,
            QINGHE_APP_DB_PATH=str(work / "app.sqlite3"), QINGHE_MODEL_DB_PATH=str(work / "model.sqlite3"),
            QINGHE_MODEL_URL=model_url, QINGHE_PASSWORD_ITERATIONS="1000", QINGHE_LOG_LEVEL="warning",
            QINGHE_SESSION_TTL_MINUTES="30", QINGHE_FORECAST_POLL_INTERVAL_SECONDS="0.03",
            QINGHE_FORECAST_JOB_TIMEOUT_SECONDS="20", QINGHE_FORECAST_IDLE_WAIT_SECONDS="0.05",
            QINGHE_FORECAST_WORKER_ENABLED="true",
        )
        base = [sys.executable, "-X", "utf8", "-m", "uvicorn"]
    procs: list[subprocess.Popen] = []
    result: dict = {
        "date": datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat(),
        "kind": "docker-compose-http-e2e" if existing_url else "real-http-e2e",
        "target": app_url,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "pass": False,
    }
    started = time.perf_counter()

    def stamp() -> str:
        return f"{time.perf_counter() - started:6.2f}s"

    def launch(tag: str, module: str, port: int) -> subprocess.Popen:
        stream = open(work / f"{tag}.log", "w", encoding="utf-8")
        proc = subprocess.Popen(base + [module, "--factory", "--port", str(port), "--log-level", "warning"], cwd=ROOT, env=dict(env, QINGHE_PORT=str(port)), stdout=stream, stderr=subprocess.STDOUT)
        stream.close()
        procs.append(proc)
        return proc

    try:
        model_proc = app_proc = None
        if not existing_url:
            model_proc = launch("model", "qinghe.model_service:create_app", model_port)
            app_proc = launch("app", "qinghe.api:create_app", app_port)
        with httpx.Client(timeout=10.0) as client:
            def wait(url: str, headers: dict | None = None) -> None:
                for _ in range(250):
                    if (model_proc is not None and model_proc.poll() is not None) or (
                        app_proc is not None and app_proc.poll() is not None
                    ):
                        raise RuntimeError("service exited early; see _probe/day28_http logs")
                    try:
                        if client.get(url, headers=headers, timeout=0.5).status_code == 200:
                            return
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                raise RuntimeError("service not ready: " + url)

            if not existing_url:
                wait(model_url + "/health", {"X-Internal-Token": TOKEN})
            wait(app_url + "/health")
            print(f"[{stamp()}] {'container Compose services' if existing_url else 'independent model-service and app'} are ready at {app_url}")
            seen_403: list[dict] = []

            def call(method: str, path: str, role: str | None = None, body: dict | None = None, *, key: str | None = None, expected: int | tuple[int, ...] = 200, absolute: str | None = None) -> httpx.Response:
                headers: dict[str, str] = {}
                if role:
                    headers["Authorization"] = "Bearer " + tokens[role]
                if key:
                    headers["Idempotency-Key"] = args.key_prefix + key
                response = client.request(method, (absolute or app_url) + path, headers=headers, json=body)
                allowed = (expected,) if isinstance(expected, int) else expected
                if response.status_code not in allowed:
                    raise AssertionError(f"{method} {path}: {response.status_code} not in {allowed}: {response.text[:700]}")
                if response.status_code == 403:
                    seen_403.append({"method": method, "path": path, "role": role, "code": response.json()["error"]["code"]})
                return response

            def obj(method: str, path: str, **kwargs) -> dict:
                return call(method, path, **kwargs).json()

            def wait_forecast(forecast_id: str) -> dict:
                for _ in range(350):
                    detail = obj("GET", f"/api/v1/forecasts/{forecast_id}", role="forecaster")
                    if detail["task_status"] == "succeeded":
                        return detail
                    assert detail["task_status"] in ("queued", "running"), detail
                    time.sleep(0.1)
                raise AssertionError(f"forecast not finished: {forecast_id}")

            tokens = {}
            for role in ("admin", "forecaster", "chief", "inspector"):
                tokens[role] = obj("POST", "/api/v1/auth/login", body={"username": role, "password": args.bootstrap_password})["access_token"]
            health = obj("GET", "/health")
            if existing_url:
                # model-service 不映射到宿主机；由 backend 的真实健康依赖证明内部连通。
                assert health["checks"]["model_service"]["status"] == "ok"
            else:
                model_health = client.get(model_url + "/health", headers={"X-Internal-Token": TOKEN})
                assert model_health.status_code == 200 and model_health.json()["status"] == "ok"
                assert client.get(model_url + "/health").status_code == 401
            assert obj("GET", "/api/v1/events", role="forecaster"), "golden events not available"
            print(f"[{stamp()}] four roles, golden events and both service health checks are live")

            def scheme(name: str, parameter: str, version: str) -> dict:
                return obj("POST", "/api/v1/schemes", role="admin", key=f"d28-create-{parameter}", expected=201, body={
                    "name": name, "basin_id": "qinghe", "model_name": "xaj", "model_version": "1.0.0",
                    "param_set_name": parameter, "param_set_version": version, "schedule_mode": "manual",
                })

            scheme_a = scheme("青河率定基线", "calib-2023A", "1.0.0")
            sid_a = scheme_a["scheme_id"]
            obj("POST", f"/api/v1/schemes/{sid_a}/activate", role="admin", key="d28-act-a", body={"reason": "启用一期率定参数集"})
            scheme_b = scheme("青河初值对照", "initial-v0", "0.1.0")
            sid_b = scheme_b["scheme_id"]
            b2 = obj("POST", f"/api/v1/schemes/{sid_b}/activate", role="admin", key="d28-act-b", body={"reason": "切换为未率定初值对照"})
            assert b2["previous_active_scheme_id"] == sid_a and b2["scheme"]["revision"] == 2
            assert obj("GET", f"/api/v1/schemes/{sid_a}", role="forecaster")["status"] == "inactive"
            rollback = obj("POST", f"/api/v1/schemes/{sid_a}/rollback", role="admin", key="d28-rollback-a", body={"reason": "对照完成回滚稳定参数集"})
            assert rollback["scheme"]["revision"] == 4 and rollback["previous_active_scheme_id"] == sid_b
            active = [s for s in obj("GET", "/api/v1/schemes", role="forecaster")["items"] if s["status"] == "active"]
            assert [(s["scheme_id"], s["param_set_name"], s["revision"]) for s in active] == [(sid_a, "calib-2023A", 4)]
            result["scheme_switch"] = {"before": ["calib-2023A", 2], "switched": ["initial-v0", 2], "after_rollback": ["calib-2023A", 4], "previous_active_scheme_id": rollback["previous_active_scheme_id"]}
            print(f"[{stamp()}] two real parameter sets switched then rolled back to {sid_a} rev 4")

            def forecast(role: str, key: str) -> dict:
                accepted = obj("POST", "/api/v1/forecasts", role=role, key=key, expected=202, body={"scheme_id": sid_a, "forecast_kind": "historical_replay", "priority": "normal", "input": {"event_id": "event1"}})
                return wait_forecast(accepted["forecast_id"])

            f1 = forecast("forecaster", "d28-f1")
            assert f1["metrics"]["dc"] > 0.99 and len(f1["points"]) == 40
            denied = call("POST", f"/api/v1/forecasts/{f1['forecast_id']}/issue", role="forecaster", key="d28-forecaster-issue", body={"opinion": "预报员尝试签发，应被拒绝"}, expected=403)
            assert denied.json()["error"]["code"] == "ROLE_NOT_ALLOWED"
            returned = obj("POST", f"/api/v1/forecasts/{f1['forecast_id']}/return", role="chief", key="d28-return-f1", body={"opinion": "请复核峰现时间说明后重新提交。"})
            assert returned["publish_status"] == "returned" and obj("GET", f"/api/v1/forecasts/{f1['forecast_id']}", role="chief")["points"] == f1["points"]
            assert call("GET", f"/api/v1/forecasts/{f1['forecast_id']}/product", role="chief", expected=409).json()["error"]["code"] == "PRODUCT_NOT_ISSUED"
            print(f"[{stamp()}] forcaster issue -> 403; chief returned draft; no product exists")

            f2 = forecast("forecaster", "d28-f2")
            product1 = obj("POST", f"/api/v1/forecasts/{f2['forecast_id']}/issue", role="chief", key="d28-issue-p1", expected=201, body={"opinion": "已复核，同意发布。"})
            digest = hashlib.sha256(canonical_json(product1["content"]).encode("utf-8")).hexdigest()
            assert product1["immutable"] is True and product1["content_sha256"] == digest and product1["issued_by"] == "usr_chief_01"
            assert product1["content"]["points"] == f2["points"] and product1["content"]["metrics"] == f2["metrics"]
            assert obj("GET", f"/api/v1/forecasts/{f2['forecast_id']}/product", role="inspector") == product1
            assert obj("GET", "/api/v1/forecasts/" + f2["forecast_id"], role="chief")["publish_status"] == "issued"
            print(f"[{stamp()}] chief issued immutable product {product1['product_id']} sha256={digest[:12]}…")

            replayed = obj("POST", f"/api/v1/forecasts/{f2['forecast_id']}/replay", role="forecaster", key="d28-replay", expected=202)
            f3 = wait_forecast(replayed["forecast_id"])
            assert f3["forecast_id"] != f2["forecast_id"] and f3["points"] == f2["points"] and f3["metrics"] == f2["metrics"]
            assert f3["snapshot"]["snapshot_id"] == f2["snapshot"]["snapshot_id"]
            product2 = obj("POST", f"/api/v1/forecasts/{f3['forecast_id']}/issue", role="chief", key="d28-issue-correction", expected=201, body={"opinion": "补发复核说明，更正产品链。", "supersedes_product_id": product1["product_id"]})
            assert product2["supersedes_product_id"] == product1["product_id"] and product2["content_sha256"] != product1["content_sha256"]
            assert obj("GET", f"/api/v1/products/{product1['product_id']}", role="chief") == product1
            result["product"] = {"product_id": product1["product_id"], "sha256": digest, "forecast_id": f2["forecast_id"], "issued_by": product1["issued_by"]}
            result["replay"] = {"source": f2["forecast_id"], "replay": f3["forecast_id"], "points_identical": True, "metrics_identical": True, "correction_product_id": product2["product_id"]}
            print(f"[{stamp()}] replay {f3['forecast_id']} matches all 40 points and metrics; correction chain readable")

            alerts = obj("GET", "/api/v1/qc/alerts?status=open&limit=100", role="inspector")["items"]
            candidates = [a for a in alerts if a["rule_code"] == "missing_value" and a["severity"] == "P1"]
            alert = (candidates or alerts)[0]
            denied_ack = call("POST", f"/api/v1/qc/alerts/{alert['alert_id']}/acknowledge", role="admin", key="d28-admin-ack", body={"note": "管理员尝试确认，应被拒绝"}, expected=403)
            assert denied_ack.json()["error"]["code"] == "ROLE_NOT_ALLOWED"
            acknowledged = obj("POST", f"/api/v1/qc/alerts/{alert['alert_id']}/acknowledge", role="inspector", key="d28-ack", body={"note": "已核对上游原始记录与补测说明。"})
            assert acknowledged["status"] == "acknowledged" and acknowledged["acknowledged_by"] == "usr_inspector_01"
            result["alert"] = {"alert_id": alert["alert_id"], "rule_code": alert["rule_code"], "severity": alert["severity"], "open_before": len(alerts), "acknowledged_by": acknowledged["acknowledged_by"]}
            print(f"[{stamp()}] missing_value alert {alert['alert_id']} acknowledged by inspector; admin -> 403")

            today = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
            monitoring = obj("GET", f"/api/v1/monitoring/daily?date={today}", role="inspector")
            assert monitoring["forecast_total"] >= 3 and monitoring["forecast_succeeded"] == monitoring["forecast_total"]
            assert monitoring["forecast_success_rate"] == 1.0 and monitoring["rolling_dc"] > 0.99 and monitoring["avg_duration_ms"] is not None
            assert call("GET", f"/api/v1/monitoring/daily?date={today}", role="forecaster", expected=403).status_code == 403
            result["monitoring"] = monitoring
            print(f"[{stamp()}] monitoring {today}: {monitoring['forecast_succeeded']}/{monitoring['forecast_total']} success, avg={monitoring['avg_duration_ms']:.1f}ms, DC={monitoring['rolling_dc']:.6f}")

            def audit(action: str) -> list[dict]:
                return obj("GET", f"/api/v1/audit-logs?action={action}&limit=100", role="admin")["items"]

            actions = ("SCHEME_CREATED", "SCHEME_ACTIVATED", "SCHEME_ROLLED_BACK", "FORECAST_REQUESTED", "FORECAST_SUCCEEDED", "FORECAST_REPLAYED", "FORECAST_RETURNED", "PRODUCT_ISSUED", "PRODUCT_CORRECTION_ISSUED", "QC_ALERT_ACKNOWLEDGED")
            counts = {name: len(audit(name)) for name in actions}
            assert all(counts[name] > 0 for name in actions), counts
            assert counts["PRODUCT_ISSUED"] == 1 and counts["PRODUCT_CORRECTION_ISSUED"] == 1
            assert counts["SCHEME_CREATED"] == 2 and counts["SCHEME_ACTIVATED"] == 2 and counts["SCHEME_ROLLED_BACK"] == 1
            assert call("GET", "/api/v1/audit-logs", role="inspector", expected=403).status_code == 403
            result["audit"] = counts
            print(f"[{stamp()}] audit chain contains every golden-path action; inspector read -> 403")

            # 后台投递线程独立于请求：等待 pending 清零并核对真实 JSONL。
            for _ in range(150):
                health = obj("GET", "/health")
                delivery = health["checks"]["notification_delivery"]
                if delivery["pending"] == 0 and delivery["failed"] == 0 and delivery["delivered"] >= 1:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError(f"notification delivery did not settle: {delivery}")
            if existing_url:
                # 命名卷内的 /data/notifications.jsonl 由 Compose 验收另行拷出核对；这里核对持久投递状态。
                assert delivery["pending"] == 0 and delivery["failed"] == 0 and delivery["delivered"] >= 7, delivery
                events, log_lines = [], []
            else:
                # 通知线程先写 JSONL 再提交 delivered；给文件落盘与健康快照一个短暂的重读窗口。
                for _ in range(50):
                    log_lines = [json.loads(line) for line in (work / "notifications.jsonl").read_text(encoding="utf-8").splitlines()]
                    events = [line["payload"]["event"] for line in log_lines]
                    corrections = {line["payload"].get("corrected") for line in log_lines if line["payload"]["event"] == "product_issued"}
                    if "product_issued" in events and "qc_alert" in events and False in corrections and True in corrections:
                        break
                    time.sleep(0.1)
                assert "product_issued" in events and "qc_alert" in events and False in corrections and True in corrections, (events, corrections)
            result["health"] = health
            result["notification_log"] = {
                "delivered": delivery["delivered"],
                "failed": delivery["failed"],
                "pending": delivery["pending"],
                "events": sorted(set(events)),
                "lines": len(log_lines),
                "jsonl_checked_by_script": not existing_url,
            }
            print(f"[{stamp()}] notification delivery settled: {delivery['delivered']} delivered, {len(log_lines)} JSONL lines read by script")
            result["rbac_403_exercised"] = seen_403
            result["finished_at"] = datetime.now(timezone.utc).isoformat()
            result["elapsed_seconds"] = round(time.perf_counter() - started, 3)
            result["pass"] = True
            print(f"HTTP_E2E_OK elapsed={result['elapsed_seconds']}s")
    except Exception as exc:
        result["failure"] = f"{type(exc).__name__}: {exc}"
        print("HTTP_E2E_FAILED " + result["failure"], file=sys.stderr)
        raise
    finally:
        for proc in reversed(procs):
            try:
                proc.terminate()
            except OSError:
                pass
        for proc in reversed(procs):
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        if args.result_json:
            target = Path(args.result_json)
            if not target.is_absolute():
                target = ROOT / target
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

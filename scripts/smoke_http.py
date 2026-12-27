#!/usr/bin/env python3
"""阶段 26 真实 HTTP 冒烟：两个 uvicorn 进程 + event1 雨量驱动新安江模型。

仅使用标准库客户端；数据落在临时目录，不写 production var/，不改冻结资料。
用法：python -X utf8 scripts/smoke_http.py [--result-json PATH]
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "stage26-real-http-internal-token"
BOOTSTRAP = "stage26-real-http-bootstrap-pass"
REQUEST_ID = "smoke-http-event1-20261226-0001"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def call(method: str, url: str, body=None, headers=None, *, expect_error=False):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
            return response.status, (json.loads(raw.decode("utf-8")) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read()
        parsed = json.loads(raw.decode("utf-8")) if raw else None
        if expect_error:
            return error.code, parsed
        raise RuntimeError(f"{method} {url} -> HTTP {error.code}: {parsed}") from None


def wait_ready(url: str, headers: dict[str, str], proc: subprocess.Popen, log) -> None:
    deadline = time.time() + 25
    while time.time() < deadline:
        if proc.poll() is not None:
            log.seek(0)
            raise RuntimeError(f"服务提前退出（{proc.returncode}）：\n{log.read()}")
        try:
            status, _ = call("GET", url, headers=headers)
            if status == 200:
                return
        except (OSError, RuntimeError):
            pass
        time.sleep(0.2)
    raise TimeoutError(f"等待服务就绪超时：{url}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result-json", type=Path)
    args = parser.parse_args()
    if not (ROOT / "src" / "qinghe").is_dir():
        raise SystemExit("请在仓库根目录运行本脚本")
    model_port, app_port = free_port(), free_port()
    model_url, app_url = f"http://127.0.0.1:{model_port}", f"http://127.0.0.1:{app_port}"
    processes: list[subprocess.Popen] = []
    logs = []
    with tempfile.TemporaryDirectory(prefix="qinghe-day26-http-") as tmp_name:
        tmp = Path(tmp_name)
        env = os.environ.copy()
        env.update({
            "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "QINGHE_BIND_HOST": "127.0.0.1",
            "QINGHE_INTERNAL_TOKEN": TOKEN, "QINGHE_BOOTSTRAP_PASSWORD": BOOTSTRAP,
            "QINGHE_APP_DB_PATH": str(tmp / "app.sqlite3"), "QINGHE_MODEL_DB_PATH": str(tmp / "model.sqlite3"),
            "QINGHE_MODEL_URL": model_url, "QINGHE_PASSWORD_ITERATIONS": "1000", "QINGHE_LOG_LEVEL": "warning",
        })
        try:
            for module, port, label in (("qinghe.model_service", model_port, "model"), ("qinghe.api", app_port, "app")):
                log = open(tmp / f"{label}.log", "w+", encoding="utf-8")
                logs.append(log)
                child_env = dict(env, QINGHE_PORT=str(port))
                proc = subprocess.Popen([sys.executable, "-m", module], cwd=ROOT, env=child_env, stdout=log, stderr=subprocess.STDOUT)
                processes.append(proc)
                if label == "model":
                    wait_ready(model_url + "/health", {"X-Internal-Token": TOKEN}, proc, log)
                else:
                    wait_ready(app_url + "/health", {}, proc, log)
            internal = {"X-Internal-Token": TOKEN}

            status, unauth = call("GET", model_url + "/health", expect_error=True)
            assert status == 401 and unauth["error"]["code"] == "INTERNAL_AUTH_FAILED"
            print(f"[auth] 模型健康检查无令牌 -> {status} {unauth['error']['code']}；有内部令牌 -> 200")
            status, health = call("GET", app_url + "/health")
            assert status == 200 and health["status"] == "ok" and all(v["status"] == "ok" for v in health["checks"].values())
            print(f"[health] app={health['status']} checks={{{', '.join(k+': '+v['status'] for k,v in health['checks'].items())}}}")
            print(f"[db] app.sqlite3={(tmp/'app.sqlite3').stat().st_size} bytes; model.sqlite3={(tmp/'model.sqlite3').stat().st_size} bytes")

            status, login = call("POST", app_url + "/api/v1/auth/login", {"username": "admin", "password": BOOTSTRAP})
            assert status == 200
            app_headers = {"Authorization": "Bearer " + login["access_token"]}
            status, me = call("GET", app_url + "/api/v1/auth/me", headers=app_headers)
            assert status == 200 and me["role"] == "admin" and me["username"] == "admin"
            status, events = call("GET", app_url + "/api/v1/events", headers=app_headers)
            assert status == 200 and len(events["items"]) == 4
            print(f"[app] admin 登录成功；events={len(events['items'])}：{', '.join(e['event_id'] for e in events['items'])}")
            status, alerts = call("GET", app_url + "/api/v1/qc/alerts?limit=100", headers=app_headers)
            assert status == 200 and alerts["total"] == 5
            print(f"[qc] 已入库质控告警 total={alerts['total']}：" + ", ".join(f"{a['event_id']}/{a['rule_code']}/{a['severity']}" for a in alerts["items"]))

            points = {}
            for station in ("QH-AREA", "QH-EVAP", "QH-OUTLET"):
                status, series = call("GET", app_url + f"/api/v1/series/{station}?event_id=event1", headers=app_headers)
                assert status == 200 and series["event_id"] == "event1" and len(series["points"]) == 40
                points[station] = series
                print(f"[series] {station} {series['station_name']} unit={series['unit']} points={len(series['points'])} qc={series['qc_summary']}")
            rain_series, evap_series = points["QH-AREA"]["points"], points["QH-EVAP"]["points"]
            rain = [p["value"] for p in rain_series]
            evap = [p["value"] for p in evap_series]
            assert all(isinstance(v, (int, float)) and v >= 0 for v in rain + evap), "event1 黄金雨量/蒸发应完整且非负"
            print(f"[forcing] event1 n={len(rain)}；rain sum={sum(rain):.3f} mm max={max(rain):.3f} mm；evap sum={sum(evap):.3f} mm")

            payload = {
                "request_id": REQUEST_ID, "basin": "qinghe",
                "params": {"model": "xaj", "model_version": "1.0.0", "param_set": "calib-2023A", "param_set_version": "1.0.0"},
                "input": {"rain_mm": rain, "evap_mm": evap, "state0": {"WU": 0.0, "WL": 0.0, "WD": 0.0, "S": 0.0}},
            }
            status, accepted = call("POST", model_url + "/api/v1/models/xaj/run", payload, internal)
            assert status == 202 and accepted["status"] == "queued" and accepted["job_id"].startswith("MJ-")
            print(f"[model] POST /api/v1/models/xaj/run -> 202 job_id={accepted['job_id']} status={accepted['status']} (state0=全零冷启动)")
            poll_count = 0
            deadline = time.time() + 25
            while True:
                poll_count += 1
                status, job = call("GET", model_url + accepted["status_url"], headers=internal)
                assert status == 200
                if job["status"] in ("succeeded", "failed"):
                    break
                if time.time() > deadline:
                    raise TimeoutError("等待模型异步作业超时")
                time.sleep(0.1)
            assert job["status"] == "succeeded", job.get("error")
            result = job["result"]
            assert len(result["points"]) == len(rain) and len(result["points"]) == 40
            assert all(set(("period_index", "sim_q_m3s", "q_in_m3s", "qs_m3s", "qi_m3s", "qg_m3s", "r_mm", "e_mm", "w_mm", "s_mm")) <= set(p) for p in result["points"])
            q = [p["sim_q_m3s"] for p in result["points"]]
            assert all(isinstance(v, float) and v == v and abs(v) != float("inf") and v >= 0 for v in q)
            peak_index = max(range(len(q)), key=lambda i: q[i])
            print(f"[model] poll x{poll_count} -> {job['status']} duration_ms={job.get('duration_ms')} points={len(q)}")
            print(f"[hydrograph] q0={q[0]:.6f}; peak={q[peak_index]:.6f} m3/s @ period_index={peak_index} ({result['points'][peak_index].get('timestamp', 'initial-cold-start')}) ; q_last={q[-1]:.6f} m3/s")
            print(f"[state_end] {json.dumps(result['state_end'], ensure_ascii=False, sort_keys=True)}")
            observed = [p["value"] for p in points["QH-OUTLET"]["points"]]
            observed_peak = max((i for i, v in enumerate(observed) if isinstance(v, (int, float))), key=lambda i: observed[i])
            print(f"[observed] QH-OUTLET peak={observed[observed_peak]:.6f} m3/s @ period_index={observed_peak}（此处仅对照输入事实；零初态冷启动不用于精度验收）")

            status, replay = call("POST", model_url + "/api/v1/models/xaj/run", payload, internal)
            assert status == 202 and replay["job_id"] == accepted["job_id"]
            print(f"[idempotency] 同键同载荷重放 -> 202 原 job_id={replay['job_id']}（未新建作业）")
            summary = {
                "date": "2026-12-26", "kind": "real-http-smoke", "health": health, "events_total": len(events["items"]),
                "alerts_total": alerts["total"], "series_points_per_station": 40,
                "forcing": {"event_id": "event1", "n": len(rain), "rain_sum_mm": sum(rain), "rain_max_mm": max(rain), "evap_sum_mm": sum(evap)},
                "model": {"request_id": REQUEST_ID, "job_id": accepted["job_id"], "status": job["status"], "duration_ms": job.get("duration_ms"), "initial_state_note": "全零冷启动，仅验证 HTTP 驱动与过程线返回；不用于精度/黄金基线验收"},
                "hydrograph": {"q_m3s": q, "period_index": list(range(len(q))), "peak_period_index": peak_index, "peak_q_m3s": q[peak_index], "state_end": result["state_end"], "rain_mm": rain, "evap_mm": evap},
                "observed_outlet": {"unit": "m3/s", "values": observed, "peak_period_index": observed_peak, "peak_value": observed[observed_peak]},
            }
            if args.result_json:
                args.result_json.parent.mkdir(parents=True, exist_ok=True)
                args.result_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"[result] 写入 {args.result_json} ({args.result_json.stat().st_size} bytes)")
            print("SMOKE_OK")
            return 0
        except Exception:
            for label, log in zip(("model", "app"), logs):
                log.flush()
                log.seek(0)
                print(f"--- {label}.log ---\n{log.read()[-5000:]}", file=sys.stderr)
            raise
        finally:
            for proc in reversed(processes):
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
            for log in logs:
                log.close()


if __name__ == "__main__":
    raise SystemExit(main())

"""质量收口阶段验收：请求/模型调用日志、健康运行指标、模型调用降级重试与失败后人工重报。"""
from __future__ import annotations

import json
import sys
import time
import unittest
import uuid
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_day27 import Day27Http, ModelBackedHttp  # noqa: E402
from qinghe.forecast_worker import ForecastFailure  # noqa: E402
from qinghe.storage import connect  # noqa: E402


def json_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class ObservabilityTests(Day27Http):
    """日志、关联 ID、敏感信息最小化与 /health 运行指标。"""

    def test_request_log_is_jsonl_correlates_request_id_and_omits_secrets(self) -> None:
        marker = "do-not-log-this-query"
        response = self.client.get(
            f"/api/v1/events?access_token={marker}&note={marker}", headers=self.forecaster,
        )
        self.assertEqual(response.status_code, 200, response.text)
        request_id = response.headers["X-Request-ID"]
        self.assertTrue(request_id.startswith("req_"))
        denied = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong-password-value"})
        self.assertEqual(denied.status_code, 401)
        self.assertTrue(denied.headers["X-Request-ID"].startswith("req_"))

        access_path = Path(self.settings.app_db_path).parent / "logs" / "access.jsonl"
        self.assertTrue(access_path.exists())
        raw = access_path.read_text(encoding="utf-8")
        records = json_lines(access_path)
        self.assertEqual(len(records), 6)  # setUp 四个角色登录 + 成功请求 + 失败登录
        for record in records:
            self.assertEqual((record["level"], record["logger"], record["event"]), ("INFO", "qinghe.access", "http_request"))
            self.assertTrue(record["ts"].endswith("Z"))
            self.assertTrue(record["request_id"].startswith("req_"))
            self.assertIn(record["method"], ("GET", "POST"))
            self.assertTrue(record["path"].startswith("/"))
            self.assertIsInstance(record["duration_ms"], (int, float))
            self.assertGreaterEqual(record["duration_ms"], 0.0)
            self.assertIn(record["status"], range(100, 600))
        allowed = {"ts", "level", "logger", "event", "request_id", "method", "path", "status", "duration_ms"}
        self.assertTrue(all(set(record) == allowed for record in records))
        matched = [record for record in records if record["request_id"] == request_id]
        self.assertEqual(len(matched), 1)
        self.assertEqual((matched[0]["method"], matched[0]["path"], matched[0]["status"]), ("GET", "/api/v1/events", 200))
        self.assertEqual(len([r for r in records if r["path"] == "/api/v1/auth/login" and r["status"] == 401]), 1)
        # 查询串（可能含令牌）、请求体和口令都不能落盘。
        for secret in (marker, "wrong-password-value", self.tokens["forecaster"]["Authorization"], self.settings.bootstrap_password):
            self.assertNotIn(secret, raw)

    def test_health_exposes_runtime_and_http_request_snapshot(self) -> None:
        self.assertEqual(self.client.get("/api/v1/events", headers=self.forecaster).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/forecasts/fc_missing", headers=self.forecaster).status_code, 404)
        first = self.client.get("/health")
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertEqual(body["checks"]["database"]["status"], "ok")
        runtime = body["checks"]["runtime"]
        self.assertEqual(runtime["status"], "ok")
        self.assertGreater(runtime["pid"], 0)
        self.assertGreaterEqual(runtime["uptime_seconds"], 0.0)
        self.assertGreaterEqual(runtime["active_threads"], 2)
        self.assertGreater(runtime["app_db_bytes"], 0)
        self.assertGreater(runtime["disk_free_bytes"], 0)
        requests = body["checks"]["http_requests"]
        self.assertEqual(requests["status"], "ok")
        self.assertEqual(requests["total_requests"], 6)  # 四次登录 + events + 404；本健康响应尚未入账
        self.assertIn("2xx", requests["status_classes"])
        self.assertIn("4xx", requests["status_classes"])
        self.assertGreaterEqual(requests["avg_duration_ms"], 0.0)
        self.assertGreaterEqual(requests["p95_duration_ms"], 0.0)
        self.assertGreaterEqual(requests["max_duration_ms"], requests["p95_duration_ms"])
        self.assertGreaterEqual(requests["max_duration_ms"], requests["avg_duration_ms"])

        second = self.client.get("/health").json()["checks"]["http_requests"]
        self.assertEqual(second["total_requests"], requests["total_requests"] + 1)
        self.assertNotIn(self.settings.internal_token, first.text)
        self.assertNotIn(self.tokens["forecaster"]["Authorization"].split(" ", 1)[1], first.text)
        # 健康检查本身也是请求：有对应访问日志行。
        access_path = Path(self.settings.app_db_path).parent / "logs" / "access.jsonl"
        self.assertEqual(len([r for r in json_lines(access_path) if r["path"] == "/health"]), 2)


class RetryForecastTests(ModelBackedHttp):
    """真实模型服务 + 确定性故障注入，验证重试预算、退避、审计与日志。"""

    def setUp(self) -> None:
        super().setUp()
        self.worker = self.app.state.forecast_worker
        self.real_run_remote = self.worker._run_remote
        self.calls: list[int] = []
        self.failures: list[ForecastFailure] = []

        def scripted(row: dict, attempt: int = 1):
            self.calls.append(attempt)
            if self.failures:
                raise self.failures.pop(0)
            return self.real_run_remote(row, attempt)

        self.worker._run_remote = scripted

    def model_logs(self) -> list[dict]:
        return json_lines(Path(self.settings.app_db_path).parent / "logs" / "model-calls.jsonl")

    def start_forecast(self) -> str:
        scheme = self.make_active()
        accepted = self.forecast(scheme["scheme_id"], key=uuid.uuid4().hex)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        return accepted.json()["forecast_id"]

    def audit_details(self, forecast_id: str, action: str) -> dict:
        with closing(connect(self.settings.app_db_path)) as conn:
            rows = conn.execute(
                "SELECT entity_id,details_json FROM audit_logs WHERE action=? ORDER BY seq", (action,),
            ).fetchall()
        matched = [json.loads(row["details_json"]) for row in rows if row["entity_id"] == forecast_id]
        self.assertEqual(len(matched), 1, (action, matched))
        return matched[0]

    def test_two_transient_failures_retry_with_backoff_then_succeed(self) -> None:
        self.failures[:] = [
            ForecastFailure("MODEL_SERVICE_UNAVAILABLE", "模型服务不可用或请求超时，请稍后重试", True),
            ForecastFailure("MODEL_JOB_TIMEOUT", "模型计算超时，请稍后重试", True),
        ]
        started = time.monotonic()
        forecast_id = self.start_forecast()
        detail = self.wait_forecast(forecast_id, timeout=15.0)
        elapsed = time.monotonic() - started
        self.assertEqual(detail["task_status"], "succeeded", detail)
        self.assertEqual(detail["attempt_count"], 3)
        self.assertIsNone(detail["error"])
        self.assertEqual(self.calls, [1, 2, 3])
        self.assertEqual(self.failures, [])
        self.assertEqual(len(detail["points"]), 40)
        self.assertAlmostEqual(detail["metrics"]["dc"], 0.9997330895237562, places=10)
        with closing(connect(self.settings.app_db_path)) as conn:
            row = conn.execute("SELECT attempt_count,task_status,error_code FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        self.assertEqual((row["attempt_count"], row["task_status"], row["error_code"]), (3, "succeeded", None))
        self.assertEqual(self.audit_details(forecast_id, "FORECAST_SUCCEEDED")["attempts"], 3)

        logs = [r for r in self.model_logs() if r.get("forecast_id") == forecast_id]
        self.assertEqual([r["attempt"] for r in logs], [1, 2, 3])
        self.assertEqual([r["outcome"] for r in logs], ["failed", "failed", "succeeded"])
        self.assertEqual([r["model_request_id"] for r in logs], [f"qhm-{forecast_id}", f"qhm-{forecast_id}-r2", f"qhm-{forecast_id}-r3"])
        self.assertEqual([r["will_retry"] for r in logs[:2]], [True, True])
        self.assertNotIn("will_retry", logs[2])
        self.assertNotIn("error_code", logs[2])
        self.assertEqual([r["retryable"] for r in logs[:2]], [True, True])
        self.assertEqual([r["error_code"] for r in logs[:2]], ["MODEL_SERVICE_UNAVAILABLE", "MODEL_JOB_TIMEOUT"])
        for record in logs:
            self.assertEqual((record["level"], record["logger"], record["event"]), ("INFO", "qinghe.model_call", "model_call"))
            self.assertGreaterEqual(record["duration_ms"], 0.0)
            self.assertTrue(record["ts"].endswith("Z"))
        # 两次退避为 0.25s + 0.5s；只做宽松下界，避免调度抖动造成伪失败。
        self.assertGreaterEqual(elapsed, 0.70)

    def test_non_retryable_failure_is_not_retried(self) -> None:
        self.failures[:] = [ForecastFailure("MODEL_SERVICE_REJECTED", "模型服务拒绝了预报作业请求", False)]
        forecast_id = self.start_forecast()
        detail = self.wait_forecast(forecast_id, timeout=12.0)
        self.assertEqual(detail["task_status"], "failed", detail)
        self.assertEqual(detail["attempt_count"], 1)
        self.assertEqual(self.calls, [1])
        error = detail["error"]
        self.assertEqual((error["code"], error["retryable"]), ("MODEL_SERVICE_REJECTED", False))
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecast_points WHERE forecast_id=?", (forecast_id,)).fetchone()["n"], 0)
        self.assertEqual(self.audit_details(forecast_id, "FORECAST_FAILED")["attempts"], 1)
        logs = [r for r in self.model_logs() if r.get("forecast_id") == forecast_id]
        self.assertEqual(len(logs), 1)
        self.assertEqual((logs[0]["attempt"], logs[0]["outcome"], logs[0]["retryable"], logs[0]["will_retry"]), (1, "failed", False, False))

    def test_retry_budget_exhausted_marks_failed_and_manual_replay_succeeds(self) -> None:
        self.failures[:] = [ForecastFailure("MODEL_JOB_TIMEOUT", "模型计算超时，请稍后重试", True) for _ in range(3)]
        forecast_id = self.start_forecast()
        detail = self.wait_forecast(forecast_id, timeout=15.0)
        self.assertEqual(detail["task_status"], "failed", detail)
        self.assertEqual(detail["attempt_count"], 3)
        self.assertEqual(self.calls, [1, 2, 3])
        error = detail["error"]
        self.assertEqual((error["code"], error["retryable"]), ("MODEL_JOB_TIMEOUT", True))
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecast_points WHERE forecast_id=?", (forecast_id,)).fetchone()["n"], 0)
        self.assertEqual(self.audit_details(forecast_id, "FORECAST_FAILED")["attempts"], 3)
        logs = [r for r in self.model_logs() if r.get("forecast_id") == forecast_id]
        self.assertEqual([(r["attempt"], r["outcome"], r["will_retry"]) for r in logs], [(1, "failed", True), (2, "failed", True), (3, "failed", False)])
        self.assertTrue(all(r["retryable"] is True for r in logs))
        self.assertEqual(len([r for r in logs if r["outcome"] == "failed"]), 3)
        self.assertEqual(len(self.model_logs()), 3)

        # 故障恢复后，值班员/预报员可从原冻结快照人工重报；原失败记录与原因不被改写。
        replay = self.client.post(
            f"/api/v1/forecasts/{forecast_id}/replay", json={},
            headers={**self.forecaster, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(replay.status_code, 202, replay.text)
        new_id = replay.json()["forecast_id"]
        self.assertNotEqual(new_id, forecast_id)
        self.assertEqual(replay.json()["replay_of_forecast_id"], forecast_id)
        replayed = self.wait_forecast(new_id, timeout=12.0)
        self.assertEqual(replayed["task_status"], "succeeded", replayed)
        self.assertEqual(replayed["attempt_count"], 1)
        self.assertEqual(replayed["replay_of_forecast_id"], forecast_id)
        self.assertEqual(len(replayed["points"]), 40)
        self.assertEqual(self.calls, [1, 2, 3, 1])
        with closing(connect(self.settings.app_db_path)) as conn:
            original = conn.execute("SELECT task_status,attempt_count,error_code FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        self.assertEqual((original["task_status"], original["attempt_count"], original["error_code"]), ("failed", 3, "MODEL_JOB_TIMEOUT"))
        self.assertEqual(self.audit_details(new_id, "FORECAST_SUCCEEDED")["attempts"], 1)


if __name__ == "__main__":
    unittest.main()

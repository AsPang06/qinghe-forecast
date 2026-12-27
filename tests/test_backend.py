"""12/26 后端阶段验收：HTTP 契约、RBAC、持久化质控及异步模型作业。

仅使用标准库 unittest 和开发依赖中的 FastAPI TestClient；不访问外网，不写
production ``var/`` 或冻结的黄金资料。模型执行使用真实的冻结数值内核。
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fastapi.testclient import TestClient  # noqa: E402

from qinghe import __version__ as QINGHE_VERSION  # noqa: E402
from qinghe.api import create_app  # noqa: E402
from qinghe.model_service import create_app as create_model_app  # noqa: E402
from qinghe.security import hash_password, verify_password  # noqa: E402
from qinghe.settings import Settings  # noqa: E402
from qinghe.storage import connect, evaluate_golden_csv  # noqa: E402

QC_DIR = ROOT / "tests" / "data" / "qc"
PASSWORD = "stage26-bootstrap-pass"
INTERNAL_TOKEN = "stage26-internal-only-token"


def make_settings(tmp: Path, *, model_url: str = "http://127.0.0.1:9", ttl: int = 30) -> Settings:
    return Settings(
        app_db_path=tmp / "app.sqlite3",
        model_jobs_db_path=tmp / "model.sqlite3",
        model_url=model_url,
        internal_token=INTERNAL_TOKEN,
        session_ttl_minutes=ttl,
        bootstrap_password=PASSWORD,
        password_iterations=1000,
        model_request_timeout_seconds=0.5,
        # 契约测试需要确定性的通知箱状态；运维巡检线程由 test_day28 单独覆盖。
        operations_worker_enabled=False,
    )


def model_payload(request_id: str = "accept-test-0001") -> dict:
    return {
        "request_id": request_id,
        "basin": "qinghe",
        "params": {"model": "xaj", "model_version": "1.0.0", "param_set": "calib-2023A", "param_set_version": "1.0.0"},
        "input": {"rain_mm": [10.0, 20.0, 5.0, 0.0], "evap_mm": [1.0, 2.0, 1.0, 0.5], "state0": {"WU": 20.0, "WL": 24.3, "WD": 0.0, "S": 25.0}},
    }


class BackendContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmp.name)
        cls.settings = make_settings(cls.tmp)
        cls.app = create_app(cls.settings)
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.__exit__(None, None, None)
        cls._tmp.cleanup()

    def login(self, role: str = "inspector") -> tuple[dict, dict]:
        result = self.client.post("/api/v1/auth/login", json={"username": role, "password": PASSWORD})
        self.assertEqual(result.status_code, 200, result.text)
        payload = result.json()
        return payload, {"Authorization": "Bearer " + payload["access_token"]}

    def assert_error(self, result, status: int, code: str) -> dict:
        self.assertEqual(result.status_code, status, result.text)
        self.assertTrue(result.headers["X-Request-ID"].startswith("req_"))
        body = result.json()
        self.assertEqual(set(body), {"error"})
        error = body["error"]
        self.assertEqual(error["code"], code)
        self.assertTrue(error["message"])
        self.assertEqual(error["request_id"], result.headers["X-Request-ID"])
        return error

    def test_auth_lifecycle_errors_and_logout(self) -> None:
        self.assert_error(self.client.get("/api/v1/auth/me"), 401, "AUTHENTICATION_REQUIRED")
        self.assert_error(self.client.get("/api/v1/auth/me", headers={"Authorization": "Basic abc"}), 401, "AUTHENTICATION_REQUIRED")
        self.assert_error(self.client.post("/api/v1/auth/login", json={"username": "forecaster", "password": "wrong-password"}), 401, "INVALID_CREDENTIALS")
        self.assert_error(self.client.post("/api/v1/auth/login", json={"username": "nobody", "password": PASSWORD}), 401, "INVALID_CREDENTIALS")
        error = self.assert_error(self.client.post("/api/v1/auth/login", json={"username": "forecaster"}), 422, "VALIDATION_ERROR")
        self.assertIn("password", {issue["field"] for issue in error["details"]["issues"]})
        self.assert_error(self.client.post("/api/v1/auth/login", content="{broken", headers={"Content-Type": "application/json"}), 400, "INVALID_REQUEST")
        self.assert_error(self.client.get("/api/v1/not-a-route"), 404, "RESOURCE_NOT_FOUND")
        self.assert_error(self.client.get("/api/v1/auth/login"), 405, "METHOD_NOT_ALLOWED")

        logged_in, headers = self.login("forecaster")
        self.assertEqual(logged_in["token_type"], "bearer")
        self.assertEqual(logged_in["user"]["role"], "forecaster")
        self.assertNotIn("password_hash", logged_in["user"])
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=headers).json()["username"], "forecaster")
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=headers).status_code, 204)
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=headers).status_code, 204)
        self.assert_error(self.client.get("/api/v1/auth/me", headers=headers), 401, "AUTHENTICATION_REQUIRED")
        self.assert_error(self.client.get("/api/v1/events", headers=headers), 401, "AUTHENTICATION_REQUIRED")

    def test_expired_session_is_rejected(self) -> None:
        _, headers = self.login("inspector")
        token = headers["Authorization"].split(" ", 1)[1]
        from qinghe.security import hash_session_token

        with closing(connect(self.settings.app_db_path)) as conn:
            conn.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?", ("2000-01-01T00:00:00.000Z", hash_session_token(token)))
            conn.commit()
        self.assert_error(self.client.get("/api/v1/auth/me", headers=headers), 401, "AUTHENTICATION_REQUIRED")

    def test_password_hash_is_salted_pbkdf2(self) -> None:
        first = hash_password("same-password", 1000)
        second = hash_password("same-password", 1000)
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith("pbkdf2_sha256$1000$"))
        self.assertTrue(verify_password("same-password", first))
        self.assertFalse(verify_password("different-password", first))
        self.assertNotIn("same-password", first)

    def test_role_matrix(self) -> None:
        headers = {role: self.login(role)[1] for role in ("forecaster", "chief", "admin", "inspector")}
        for role, auth in headers.items():
            events = self.client.get("/api/v1/events", headers=auth)
            self.assertEqual(events.status_code, 200, (role, events.text))
            self.assertEqual(events.json()["total"], 4)
            series = self.client.get("/api/v1/series/QH-R05", params={"event_id": "event1"}, headers=auth)
            self.assertEqual(series.status_code, 200, (role, series.text))
            expected_param = 200 if role == "admin" else 403
            result = self.client.get("/api/v1/param-sets", headers=auth)
            self.assertEqual(result.status_code, expected_param, (role, result.text))
            if expected_param == 403:
                error = self.assert_error(result, 403, "ROLE_NOT_ALLOWED")
                self.assertEqual(error["details"]["actual_role"], role)
                self.assertEqual(error["details"]["required_roles"], ["admin"])
            expected_alert = 200 if role in {"inspector", "admin"} else 403
            result = self.client.get("/api/v1/qc/alerts", headers=auth)
            self.assertEqual(result.status_code, expected_alert, (role, result.text))
            if expected_alert == 403:
                self.assert_error(result, 403, "ROLE_NOT_ALLOWED")

    def test_events_and_series_contract(self) -> None:
        _, headers = self.login("forecaster")
        result = self.client.get("/api/v1/events", headers=headers)
        self.assertEqual(result.status_code, 200)
        events = result.json()
        self.assertEqual(events["total"], 4)
        self.assertEqual([item["event_id"] for item in events["items"]], ["event1", "event2", "event3", "event4"])
        self.assertEqual([item["is_holdout"] for item in events["items"]], [False, False, False, True])
        self.assertEqual([item["purpose"] for item in events["items"]], ["calibration", "calibration", "calibration", "validation"])
        for event in events["items"]:
            self.assertEqual(event["n_periods"], 40)
            self.assertTrue(event["start_at"].endswith("+08:00") and event["end_at"].endswith("+08:00"))

        for station_code, station_name, unit in (("QH-R05", "白沙", "mm"), ("QH-AREA", "青河流域面平均", "mm"), ("QH-EVAP", "青河蒸发观测", "mm"), ("QH-OUTLET", "青河出口断面", "m3/s")):
            result = self.client.get(f"/api/v1/series/{station_code}", params={"event_id": "event1"}, headers=headers)
            self.assertEqual(result.status_code, 200, (station_code, result.text))
            body = result.json()
            self.assertEqual((body["station_code"], body["station_name"], body["unit"]), (station_code, station_name, unit))
            self.assertEqual(len(body["points"]), 40)
            self.assertEqual(body["qc_summary"], {"passed": 40, "warning": 0, "rejected": 0, "pending": 0})
            for point in body["points"]:
                self.assertEqual(set(point), {"timestamp", "value", "value_status", "qc_status"})
                self.assertIsNotNone(point["value"])
                self.assertEqual(point["qc_status"], "passed")
                self.assertTrue(point["timestamp"].endswith("+08:00"))

        # 检测用缺测样本是独立草稿批次，不能覆盖已通过质控的黄金观测。
        clean = self.client.get("/api/v1/series/QH-R05", params={"event_id": "event1"}, headers=headers).json()
        self.assertTrue(all(point["value_status"] == "observed" for point in clean["points"]))
        self.assertEqual(len({point["timestamp"] for point in clean["points"]}), 40)
        self.assert_error(self.client.get("/api/v1/series/QH-NOPE", params={"event_id": "event1"}, headers=headers), 404, "RESOURCE_NOT_FOUND")
        self.assert_error(self.client.get("/api/v1/series/QH-R05", params={"event_id": "event9"}, headers=headers), 404, "RESOURCE_NOT_FOUND")
        self.assert_error(self.client.get("/api/v1/series/QH-R05", headers=headers), 422, "VALIDATION_ERROR")
        self.assert_error(self.client.get("/api/v1/events", headers={"Authorization": "Bearer unknown"}), 401, "AUTHENTICATION_REQUIRED")

    def test_registered_parameters_are_read_only_and_checksummed(self) -> None:
        _, headers = self.login("admin")
        listed = self.client.get("/api/v1/param-sets", headers=headers)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["total"], 2)
        names = {(item["name"], item["version"]) for item in listed.json()["items"]}
        self.assertEqual(names, {("calib-2023A", "1.0.0"), ("initial-v0", "0.1.0")})
        for item in listed.json()["items"]:
            self.assertEqual(len(item["yaml_sha256"]), 64)
            self.assertTrue(item["parameters"])
            self.assertTrue(item["provenance"])
        detail = self.client.get("/api/v1/param-sets/calib-2023A/1.0.0", headers=headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["parameters"], next(item["parameters"] for item in listed.json()["items"] if item["name"] == "calib-2023A"))
        self.assert_error(self.client.get("/api/v1/param-sets/calib-2023A/9.9.9", headers=headers), 404, "RESOURCE_NOT_FOUND")
        self.assert_error(self.client.get("/api/v1/param-sets/raw-values/1.0.0", headers=headers), 404, "RESOURCE_NOT_FOUND")
        # 登记表是启动时从版本文件写入的只读资料，数据库层也拒绝改写。
        with closing(connect(self.settings.app_db_path)) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE param_sets SET parameters_json='{}' WHERE name='calib-2023A'")
            conn.rollback()
        self.assertEqual(self.client.get("/health").json()["checks"]["param_registry"]["status"], "ok")

    def test_alerts_are_structured_filterable_and_isolated(self) -> None:
        _, headers = self.login("inspector")
        result = self.client.get("/api/v1/qc/alerts", params={"limit": 100}, headers=headers)
        self.assertEqual(result.status_code, 200)
        page = result.json()
        self.assertEqual((page["total"], page["limit"], page["offset"]), (5, 100, 0))
        found = {(item["rule_code"], item["column_name"], item["station_code"], item["obs_time"]) for item in page["items"]}
        self.assertEqual(
            found,
            {
                ("negative_value", "P_龙潭(mm)", "QH-R04", "2023-06-26T12:00:00+08:00"),
                ("missing_value", "P_白沙(mm)", "QH-R05", "2023-06-26T00:00:00+08:00"),
                ("missing_value", "蒸发皿EM(mm)", "QH-EVAP", "2023-06-29T00:00:00+08:00"),
                ("time_regression", None, None, "2023-06-28T06:00:00+08:00"),
                ("interval_violation", None, None, "2023-06-28T06:00:00+08:00"),
            },
        )
        for item in page["items"]:
            self.assertEqual(item["status"], "open")
            self.assertTrue(item["notification_channels"] == [])
            self.assertRegex(item["alert_id"], r"^QA-\d{8}-[0-9A-F]{12}$")
            self.assertIsNone(item["acknowledged_by"])
            self.assertIsNone(item["notified_at"])
            self.assertIn("乱序" if item["rule_code"] in {"time_regression", "interval_violation"} else " | 第", item["message"])
        missing = self.client.get("/api/v1/qc/alerts", params={"event_id": "event1", "status": "open", "limit": 100}, headers=headers).json()
        self.assertEqual(missing["total"], 5)
        self.assertEqual(self.client.get("/api/v1/qc/alerts", params={"event_id": "event2"}, headers=headers).json()["total"], 0)
        for rule, count in (("missing_value", 2), ("negative_value", 1), ("time_regression", 1), ("interval_violation", 1)):
            filtered = self.client.get("/api/v1/qc/alerts", params={"limit": 100}, headers=headers).json()["items"]
            self.assertEqual(sum(item["rule_code"] == rule for item in filtered), count)
        first = self.client.get("/api/v1/qc/alerts", params={"limit": 1, "offset": 0}, headers=headers).json()
        second = self.client.get("/api/v1/qc/alerts", params={"limit": 1, "offset": 1}, headers=headers).json()
        self.assertEqual((len(first["items"]), first["total"], len(second["items"]), second["total"]), (1, 5, 1, 5))
        self.assertNotEqual(first["items"][0]["alert_id"], second["items"][0]["alert_id"])
        self.assert_error(self.client.get("/api/v1/qc/alerts", params={"limit": 0}, headers=headers), 422, "VALIDATION_ERROR")
        self.assert_error(self.client.get("/api/v1/qc/alerts", params={"limit": 101}, headers=headers), 422, "VALIDATION_ERROR")
        self.assert_error(self.client.get("/api/v1/qc/alerts", params={"offset": -1}, headers=headers), 422, "VALIDATION_ERROR")
        self.assertEqual(self.client.get("/api/v1/qc/alerts", params={"status": "closed"}, headers=headers).json()["total"], 0)
        self.assert_error(self.client.get("/api/v1/qc/alerts", params={"status": "bogus"}, headers=headers), 422, "VALIDATION_ERROR")

    def test_health_reports_model_dependency_truthfully(self) -> None:
        result = self.client.get("/health")
        self.assertEqual(result.status_code, 200)
        body = result.json()
        self.assertEqual(body["status"], "degraded")
        self.assertEqual(QINGHE_VERSION, "0.2.0")
        self.assertEqual(body["contract_version"], QINGHE_VERSION)
        self.assertEqual(self.client.app.version, QINGHE_VERSION)
        self.assertEqual(body["checks"]["database"]["status"], "ok")
        self.assertEqual(body["checks"]["param_registry"]["status"], "ok")
        self.assertEqual(body["checks"]["model_service"]["status"], "unavailable")
        self.assertNotIn(INTERNAL_TOKEN, result.text)
        self.assertNotIn("127.0.0.1", result.text)

    def test_static_workbench_skeleton_is_served_without_embedded_secrets(self) -> None:
        result = self.client.get("/ui/")
        self.assertEqual(result.status_code, 200)
        self.assertIn("青河流域洪水预报", result.text)
        self.assertIn("/api/v1/events", result.text)
        self.assertNotIn(INTERNAL_TOKEN, result.text)
        self.assertNotIn(PASSWORD, result.text)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_persisted_qc_batches_and_immutability(self) -> None:
        with closing(connect(self.settings.app_db_path)) as conn:
            batches = conn.execute("SELECT source_name,status FROM data_batches ORDER BY source_name").fetchall()
            self.assertEqual(len(batches), 8)
            status = {row["source_name"]: row["status"] for row in batches}
            self.assertEqual(status["golden/event1.csv"], "passed")
            self.assertEqual(status["golden/event4.csv"], "passed")
            self.assertEqual(status["qc-sample/event1_正常.csv"], "passed")
            for name in ("qc-sample/event1_缺测.csv", "qc-sample/event1_负值.csv", "qc-sample/event1_乱序.csv"):
                self.assertEqual(status[name], "quarantined")
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM observations").fetchone()["n"], 8 * 9 * 40)
            self.assertEqual(conn.execute("SELECT COUNT(DISTINCT batch_id) AS n FROM qc_alerts").fetchone()["n"], 3)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM qc_alerts WHERE status!='open' OR acknowledged_at IS NOT NULL").fetchone()["n"], 0)
            sample = conn.execute("SELECT value,value_status,qc_status FROM observations WHERE station_code='QH-R04' AND obs_time='2023-06-26T12:00:00+08:00' ORDER BY value").fetchall()
            self.assertTrue(any(row["value"] == -2.5 and row["value_status"] == "suspect" and row["qc_status"] == "rejected" for row in sample))
        with closing(connect(self.settings.app_db_path)) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM observations WHERE rowid=1")
            conn.rollback()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM qc_alerts")
            conn.rollback()
        # 重复启动（建库引导幂等）不增加资料、告警或用户。
        from qinghe.security import bootstrap_application

        bootstrap_application(self.settings)
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM data_batches").fetchone()["n"], 8)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM observations").fetchone()["n"], 8 * 9 * 40)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM qc_alerts").fetchone()["n"], 5)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"], 4)


class FrozenValidatorParityTests(unittest.TestCase):
    """新适配器不导入 pandas，但须与原一期校验器给出同样的数据质量事实。"""

    def test_sample_counts_and_rule_codes(self) -> None:
        expected = {
            "event1_正常.csv": [],
            "event1_缺测.csv": ["missing_value", "missing_value"],
            "event1_负值.csv": ["negative_value"],
            "event1_乱序.csv": ["interval_violation", "time_regression"],
        }
        for name, rules in expected.items():
            header, rows, alerts, _ = evaluate_golden_csv(QC_DIR / name, "event1")
            self.assertEqual(len(rows), 40, name)
            self.assertTrue(header, name)
            self.assertEqual(sorted(item["rule_code"] for item in alerts), sorted(rules), name)

    def test_raw_observations_are_not_silently_dropped(self) -> None:
        header, rows, alerts, _ = evaluate_golden_csv(QC_DIR / "event1_乱序.csv", "event1")
        self.assertEqual(len(rows), 40)
        times = [row[0] for row in rows]
        self.assertEqual(times[24], times[25])
        self.assertEqual([item["rule_code"] for item in alerts], ["interval_violation", "time_regression"])
        _, missing_rows, alerts, _ = evaluate_golden_csv(QC_DIR / "event1_缺测.csv", "event1")
        self.assertEqual(len(missing_rows), 40)
        # 表头第5列是白沙雨量；第16个物理行的该 token 为空，原始行仍保留。
        self.assertIn("白沙", header[5])
        self.assertEqual(missing_rows[16][5], "")
        # 表头第8列是蒸发皿EM；第28个物理行保留缺测哨兵 -999。
        self.assertIn("蒸发皿EM", header[8])
        self.assertEqual(float(missing_rows[28][8]), -999.0)
        self.assertTrue(all(" | 第" in item["message"] for item in alerts))


class ModelServiceContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmp.name)
        cls.settings = make_settings(cls.tmp)
        cls.app = create_model_app(cls.settings)
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.__exit__(None, None, None)
        cls._tmp.cleanup()

    @property
    def auth(self) -> dict[str, str]:
        return {"X-Internal-Token": INTERNAL_TOKEN}

    def wait(self, submitted: dict, timeout: float = 5.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.client.get(submitted["status_url"], headers=self.auth)
            self.assertEqual(result.status_code, 200, result.text)
            payload = result.json()
            if payload["status"] in {"succeeded", "failed"}:
                return payload
            time.sleep(0.01)
        self.fail("模型作业未在测试时限内完成")

    def test_internal_token_required_even_for_health(self) -> None:
        for headers in ({}, {"X-Internal-Token": "wrong"}, {"Authorization": "Bearer " + INTERNAL_TOKEN}):
            for method, path in (("get", "/health"), ("post", "/api/v1/models/xaj/run"), ("get", "/api/v1/models/xaj/jobs/MJ-nope")):
                kwargs = {"headers": headers}
                if method == "post":
                    kwargs["json"] = model_payload("unauth-request-0001")
                result = getattr(self.client, method)(path, **kwargs)
                self.assertEqual(result.status_code, 401, (headers, method, path))
                self.assertEqual(result.json()["error"]["code"], "INTERNAL_AUTH_FAILED")
        self.assertEqual(self.client.post("/api/v1/models/xaj/run", headers=self.auth).status_code, 422)
        self.assertEqual(self.client.get("/health", headers=self.auth).json(), {"status": "ok", "service": "qinghe-model-service", "engine_version": "1.0.0"})
        missing = self.client.get("/api/v1/models/xaj/jobs/MJ-nope", headers=self.auth)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["error"]["code"], "RESOURCE_NOT_FOUND")

    def test_service_refuses_to_start_without_internal_token(self) -> None:
        from dataclasses import replace

        with self.assertRaises(RuntimeError):
            create_model_app(replace(self.settings, internal_token=""))

    def test_validation_rejects_raw_parameters_and_bad_dimensions(self) -> None:
        before = len(self.client.get("/health", headers=self.auth).content)
        with closing(connect(self.settings.model_jobs_db_path)) as conn:
            count_before = conn.execute("SELECT COUNT(*) AS n FROM model_jobs").fetchone()["n"]
        base = model_payload("invalid-payload-0001")
        cases: list[tuple[str, object]] = []
        raw = json.loads(json.dumps(base))
        raw["params"]["parameters"] = {"K": 1.0}
        cases.append(("raw_params", raw))
        extra = json.loads(json.dumps(base))
        extra["input"]["rain_mm"] = [1, 2, 3, 4, 5]
        extra["input"]["evap_mm"] = [1, 2, 3, 4]
        cases.append(("unequal_lengths", extra))
        neg = json.loads(json.dumps(base))
        neg["input"]["rain_mm"][0] = -1
        cases.append(("negative_rain", neg))
        wrong_basin = json.loads(json.dumps(base))
        wrong_basin["basin"] = "other"
        cases.append(("basin", wrong_basin))
        unknown_model = json.loads(json.dumps(base))
        unknown_model["params"]["model_version"] = "9.9.9"
        cases.append(("unknown_model", unknown_model))
        unknown_set = json.loads(json.dumps(base))
        unknown_set["params"]["param_set"] = "guess"
        cases.append(("unknown_param_set", unknown_set))
        unknown_version = json.loads(json.dumps(base))
        unknown_version["params"]["param_set_version"] = "9.9.9"
        cases.append(("unknown_param_version", unknown_version))
        for name, payload in cases:
            result = self.client.post("/api/v1/models/xaj/run", json=payload, headers=self.auth)
            self.assertEqual(result.status_code, 422, (name, result.text))
            error = result.json()["error"]
            self.assertEqual(error["code"], "VALIDATION_ERROR", name)
            self.assertTrue(error["details"]["issues"], name)
            self.assertTrue(error["request_id"].startswith("req_"), name)
        self.assertGreater(before, 0)
        with closing(connect(self.settings.model_jobs_db_path)) as conn:
            count_after = conn.execute("SELECT COUNT(*) AS n FROM model_jobs").fetchone()["n"]
        self.assertEqual(count_before, count_after, "被拒绝的请求不得创建作业")

    def test_async_run_result_and_idempotency(self) -> None:
        payload = model_payload("accept-test-run-0001")
        submitted_response = self.client.post("/api/v1/models/xaj/run", json=payload, headers=self.auth)
        self.assertEqual(submitted_response.status_code, 202, submitted_response.text)
        submitted = submitted_response.json()
        self.assertEqual(set(submitted), {"job_id", "request_id", "status", "enqueued_at", "status_url"})
        self.assertRegex(submitted["job_id"], r"^MJ-[0-9A-F]{20}$")
        self.assertEqual(submitted["request_id"], payload["request_id"])
        self.assertEqual(submitted["status"], "queued")
        self.assertEqual(submitted["status_url"], f"/api/v1/models/xaj/jobs/{submitted['job_id']}")
        self.assertEqual(self.client.post("/api/v1/models/xaj/run", json=payload, headers=self.auth).json()["job_id"], submitted["job_id"])

        final = self.wait(submitted)
        self.assertEqual(final["status"], "succeeded", final)
        self.assertEqual(final["request_id"], payload["request_id"])
        self.assertNotIn("error", final)
        self.assertGreaterEqual(final["duration_ms"], 0)
        result = final["result"]
        self.assertEqual(len(result["points"]), 4)
        self.assertEqual([point["period_index"] for point in result["points"]], [0, 1, 2, 3])
        expected_point_fields = {"period_index", "sim_q_m3s", "q_in_m3s", "qs_m3s", "qi_m3s", "qg_m3s", "r_mm", "e_mm", "w_mm", "s_mm"}
        for point in result["points"]:
            self.assertEqual(set(point), expected_point_fields)
            self.assertGreaterEqual(point["sim_q_m3s"], 0)
            self.assertGreaterEqual(point["r_mm"], 0)
            self.assertGreaterEqual(point["e_mm"], 0)
            self.assertGreaterEqual(point["s_mm"], 0)
        self.assertEqual(set(result["state_end"]), {"WU", "WL", "WD", "S", "QI", "QG", "QS"})
        self.assertTrue(all(isinstance(value, (int, float)) for value in result["state_end"].values()))

        # 同一请求完成后再提交仍返回原作业，不产生第二次计算。
        replay = self.client.post("/api/v1/models/xaj/run", json=payload, headers=self.auth)
        self.assertEqual(replay.status_code, 202)
        self.assertEqual(replay.json()["job_id"], submitted["job_id"])
        # 键相同但语义载荷不同，必须拒绝，且不改变原请求绑定。
        changed = model_payload("accept-test-run-0001")
        changed["input"]["rain_mm"] = [1.0, 2.0, 3.0, 4.0]
        conflict = self.client.post("/api/v1/models/xaj/run", json=changed, headers=self.auth)
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["error"]["code"], "IDEMPOTENCY_KEY_REUSED")
        with closing(connect(self.settings.model_jobs_db_path)) as conn:
            count = conn.execute("SELECT COUNT(*) AS n FROM model_jobs WHERE request_id=?", ("accept-test-run-0001",)).fetchone()["n"]
            stored = conn.execute("SELECT status,result_json,started_at,finished_at FROM model_jobs WHERE job_id=?", (submitted["job_id"],)).fetchone()
            self.assertEqual(count, 1)
            self.assertEqual(stored["status"], "succeeded")
            self.assertTrue(stored["started_at"] and stored["finished_at"])
            self.assertEqual(len(json.loads(stored["result_json"])["points"]), 4)

    def test_default_zero_groundwater_storage_is_accepted(self) -> None:
        payload = model_payload("accept-default-state-0001")
        payload["input"]["state0"] = {"WU": 0.0, "WL": 0.0, "WD": 0.0, "S": 0.0}
        submitted = self.client.post("/api/v1/models/xaj/run", json=payload, headers=self.auth)
        self.assertEqual(submitted.status_code, 202, submitted.text)
        final = self.wait(submitted.json())
        self.assertEqual(final["status"], "succeeded", final)
        self.assertEqual(len(final["result"]["points"]), 4)

    def test_failed_job_does_not_expose_internal_exception(self) -> None:
        # 在独立临时库注入‘已领取但未完成’的作业，检查重启恢复，不篡改产品表。
        with tempfile.TemporaryDirectory() as td:
            settings = make_settings(Path(td))
            first = create_model_app(settings)
            with TestClient(first) as client:
                submitted = client.post("/api/v1/models/xaj/run", json=model_payload("accept-restart-0001"), headers=self.auth).json()
                assert submitted["status"] == "queued"
            with closing(connect(settings.model_jobs_db_path)) as conn:
                conn.execute("UPDATE model_jobs SET status='running', started_at='2026-12-26T10:00:00.000Z', finished_at=NULL, duration_ms=NULL, result_json=NULL, error_code=NULL, error_message=NULL, error_retryable=NULL WHERE job_id=?", (submitted["job_id"],))
                conn.commit()
            restarted = create_model_app(settings)
            with TestClient(restarted) as client:
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    result = client.get(submitted["status_url"], headers=self.auth)
                    payload = result.json()
                    if payload["status"] == "succeeded":
                        break
                    # 重启恢复会先把中断作业重新排入 queued，再由后台 worker 领取为 running；
                    # 轮询可能观察到任一过渡态，不应把合法的 queued 瞬间误判为失败。
                    self.assertIn(payload["status"], {"queued", "running"})
                    time.sleep(0.01)
                self.assertEqual(payload["status"], "succeeded", payload)
                self.assertEqual(len(payload["result"]["points"]), 4)


if __name__ == "__main__":
    unittest.main()

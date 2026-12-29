"""交接补强增量验收：R1 运行阈值可配置、R2 质控范围/跳变规则与旧库迁移。

数值内核保持冻结：6h 步长是领域常量，不由环境变量改变；可配置项只影响
运行策略（超时、滚动窗口、精度等级标签）和质指控告判定。
"""
from __future__ import annotations

import copy
import dataclasses
import os
import sqlite3
import unittest
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]

from fastapi.testclient import TestClient  # noqa: E402

from qinghe.api import create_app  # noqa: E402
from qinghe.forecasting import accuracy_grade as grade  # noqa: E402
from qinghe.qc import get_daily_monitoring  # noqa: E402
from qinghe.settings import Settings  # noqa: E402
from qinghe.storage import connect, evaluate_golden_csv, import_golden_event, initialize_app_database  # noqa: E402
from test_day27 import PASSWORD, ModelBackedHttp, workdir  # noqa: E402

QC_EXTRA = ROOT / "tests" / "data" / "qc_extra"
QC_DIR = ROOT / "tests" / "data" / "qc"
OLD_QC_ALERTS_SQL = """
CREATE TABLE qc_alerts (
  alert_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL REFERENCES data_batches(batch_id),
  event_id TEXT,
  obs_time TEXT,
  station_code TEXT,
  column_name TEXT,
  rule_code TEXT NOT NULL CHECK(rule_code IN ('missing_value','negative_value','time_regression','interval_violation','schema_violation','range_violation')),
  severity TEXT NOT NULL CHECK(severity IN ('P1','P2')),
  message TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','acknowledged','closed')),
  detected_at TEXT NOT NULL,
  notified_at TEXT,
  acknowledged_by TEXT,
  acknowledged_at TEXT,
  note TEXT,
  notification_channels TEXT NOT NULL DEFAULT '[]'
);
CREATE TRIGGER qc_alerts_no_delete BEFORE DELETE ON qc_alerts
BEGIN SELECT RAISE(ABORT, 'quality alerts are retained'); END;
"""


class RuntimeThresholdConfigTests(unittest.TestCase):
    def test_settings_env_overrides_defaults_and_rejects_invalid_values(self) -> None:
        with patch.dict(os.environ, {
            "QINGHE_MODEL_REQUEST_TIMEOUT_SECONDS": "2.5",
            "QINGHE_MONITORING_ROLLING_DAYS": "14",
            "QINGHE_ACCURACY_GRADE_THRESHOLDS": "0.95, 0.80, 0.60",
        }, clear=False):
            settings = Settings.from_env()
        self.assertEqual(settings.model_request_timeout_seconds, 2.5)
        self.assertEqual(settings.monitoring_rolling_days, 14)
        self.assertEqual(settings.accuracy_grade_thresholds, (0.95, 0.80, 0.60))
        settings.validate()

        invalid_env = {
            "QINGHE_MODEL_REQUEST_TIMEOUT_SECONDS": ["0", "-1", "nan", "inf", "abc"],
            "QINGHE_MONITORING_ROLLING_DAYS": ["0", "-3", "1.5"],
            "QINGHE_ACCURACY_GRADE_THRESHOLDS": ["0.9,0.7", "0.7,0.9,0.5", "0.9,0.9,0.5", "1.0,0.7,0.5", "0.9,0.7,nan"],
        }
        for name, values in invalid_env.items():
            for value in values:
                with self.subTest(name=name, value=value), patch.dict(os.environ, {name: value}, clear=False):
                    with self.assertRaises(ValueError):
                        Settings.from_env()

        base = Settings.from_env()
        for overrides in (
            {"model_request_timeout_seconds": float("nan")},
            {"monitoring_rolling_days": True},
            {"accuracy_grade_thresholds": (0.8, 0.9, 0.5)},
            {"accuracy_grade_thresholds": (1.0, 0.7, 0.5)},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    dataclasses.replace(base, **overrides).validate()

    def test_grade_thresholds_change_label_only(self) -> None:
        self.assertEqual(grade(0.80, (0.90, 0.70, 0.50)), "乙级")
        self.assertEqual(grade(0.80, (0.90, 0.85, 0.75)), "丙级")
        self.assertEqual(grade(0.80, (0.90, 0.85, 0.82)), "不及格")
        self.assertEqual(grade(0.80), grade(0.80, (0.90, 0.70, 0.50)))


class QcRuleAndImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = workdir("Day30Qc")

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_range_and_jump_alerts_on_new_samples(self) -> None:
        _, _, range_alerts, _ = evaluate_golden_csv(QC_EXTRA / "event1_越界.csv", "event1")
        by_code = {}
        for alert in range_alerts:
            by_code.setdefault(alert["rule_code"], []).append(alert)
        self.assertEqual(len(by_code.get("range_violation", [])), 1, range_alerts)
        self.assertEqual(by_code["range_violation"][0]["column_name"], "P_青岭(mm)")
        self.assertIn("350", by_code["range_violation"][0]["message"])
        self.assertEqual(by_code["range_violation"][0]["severity"], "P1")
        self.assertEqual(by_code["range_violation"][0]["_cell"], [20, 1])
        self.assertNotIn("jump_violation", by_code)

        _, _, jump_alerts, _ = evaluate_golden_csv(QC_EXTRA / "event1_跳变.csv", "event1")
        jump = [alert for alert in jump_alerts if alert["rule_code"] == "jump_violation"]
        self.assertEqual(len(jump), 1, jump_alerts)
        self.assertEqual(jump[0]["column_name"], "P_青岭(mm)")
        self.assertEqual(jump[0]["_cell"], [39, 1])
        self.assertIn("120", jump[0]["message"])

        _, _, normal_alerts, _ = evaluate_golden_csv(QC_DIR / "event1_正常.csv", "event1")
        self.assertEqual(normal_alerts, [])

    def test_rule_definition_is_validated_and_all_missing_sentinels_apply(self) -> None:
        import yaml

        rules = yaml.safe_load((ROOT / "configs" / "qc" / "rules.yaml").read_text(encoding="utf-8"))
        bad_interval = copy.deepcopy(rules)
        bad_interval["expected_interval_hours"] = 12.0
        with self.assertRaises(ValueError) as caught:
            evaluate_golden_csv(QC_DIR / "event1_正常.csv", "event1", rules=bad_interval)
        self.assertIn("DT_H", str(caught.exception))
        bad_range = copy.deepcopy(rules)
        bad_range["rules"]["range_violation"]["limits"]["P_青岭(mm)"] = {"min": 10.0, "max": 5.0}
        with self.assertRaises(ValueError):
            evaluate_golden_csv(QC_DIR / "event1_正常.csv", "event1", rules=bad_range)
        bad_column = copy.deepcopy(rules)
        bad_column["rules"]["jump_violation"]["thresholds"]["不存在列"] = 1.0
        with self.assertRaises(ValueError):
            evaluate_golden_csv(QC_DIR / "event1_正常.csv", "event1", rules=bad_column)

        multi = copy.deepcopy(rules)
        multi["missing_sentinels"] = [-999.0, -99.0]
        lines = (QC_DIR / "event1_正常.csv").read_text(encoding="utf-8-sig").splitlines()
        cells = lines[1].split(",")
        cells[1] = "-99.0"
        lines[1] = ",".join(cells)
        sample = self.tmp / "event1_multi_sentinel.csv"
        sample.write_text("\n".join(lines) + "\n", encoding="utf-8")
        _, _, alerts, _ = evaluate_golden_csv(sample, "event1", rules=multi)
        missing = [alert for alert in alerts if alert["rule_code"] == "missing_value"]
        self.assertEqual(len(missing), 1, alerts)
        self.assertIn("-99", missing[0]["message"])
        self.assertNotIn("range_violation", {alert["rule_code"] for alert in alerts})
        self.assertNotIn("jump_violation", {alert["rule_code"] for alert in alerts})

    def test_import_quarantines_new_alerts_and_keeps_raw_token(self) -> None:
        db = self.tmp / "qc.sqlite3"
        initialize_app_database(db)
        result = import_golden_event(
            "event1", db_path=db, csv_path=QC_EXTRA / "event1_越界.csv", source_name="tests/data/qc_extra/event1_越界.csv",
        )
        self.assertFalse(result.reused)
        with closing(connect(db)) as conn:
            batch = conn.execute("SELECT status, alert_count FROM data_batches WHERE batch_id=?", (result.batch_id,)).fetchone()
            self.assertEqual((batch["status"], batch["alert_count"]), ("quarantined", len(result.alerts)))
            alert = conn.execute(
                "SELECT rule_code, column_name, obs_time, status FROM qc_alerts WHERE batch_id=? AND rule_code='range_violation'",
                (result.batch_id,),
            ).fetchone()
            self.assertIsNotNone(alert)
            self.assertEqual((alert["column_name"], alert["status"]), ("P_青岭(mm)", "open"))
            raw = conn.execute(
                "SELECT raw_token, value, value_status, qc_status FROM observations WHERE batch_id=? AND row_no=? AND station_code='QH-R01'",
                (result.batch_id, 21),
            ).fetchone()
            self.assertEqual((raw["raw_token"], raw["value"], raw["value_status"], raw["qc_status"]), ("350.0", 350.0, "observed", "rejected"))

    def test_old_qc_alert_check_migrates_and_preserves_rows(self) -> None:
        db = self.tmp / "migrate.sqlite3"
        initialize_app_database(db)
        with closing(connect(db)) as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.executescript(
                "DROP TRIGGER qc_alerts_no_delete; DROP TABLE qc_alerts; " + OLD_QC_ALERTS_SQL
                + "INSERT INTO qc_alerts(alert_id,batch_id,rule_code,severity,message,detected_at) "
                + "VALUES('QA-legacy','QB-legacy','range_violation','P1','旧库告警','2026-01-01T00:00:00.000Z');"
            )
            conn.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO qc_alerts(alert_id,batch_id,rule_code,severity,message,detected_at) VALUES('QA-new','QB-legacy','jump_violation','P1','新规则','2026-01-01T00:00:00.000Z')"
                )
            conn.rollback()

        initialize_app_database(db)
        with closing(connect(db)) as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            legacy = conn.execute("SELECT rule_code, message, status FROM qc_alerts WHERE alert_id='QA-legacy'").fetchone()
            self.assertEqual((legacy["rule_code"], legacy["message"], legacy["status"]), ("range_violation", "旧库告警", "open"))
            conn.execute(
                "INSERT INTO qc_alerts(alert_id,batch_id,rule_code,severity,message,detected_at) VALUES('QA-new','QB-legacy','jump_violation','P1','新规则','2026-01-01T00:00:00.000Z')"
            )
            conn.commit()
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM qc_alerts").fetchone()["n"], 2)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM qc_alerts WHERE alert_id='QA-new'")
            indexes = {row["name"] for row in conn.execute("PRAGMA index_list('qc_alerts')").fetchall()}
            self.assertTrue({"ix_qc_alerts_batch", "ix_qc_alerts_event"} <= indexes)


class RuntimeThresholdModelTests(ModelBackedHttp):
    def setUp(self) -> None:
        super().setUp()
        self.scheme = self.make_active()
        accepted = self.forecast(self.scheme["scheme_id"], key=uuid.uuid4().hex)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        self.forecast_id = accepted.json()["forecast_id"]
        self.detail = self.wait_forecast(self.forecast_id)
        self.assertEqual(self.detail["task_status"], "succeeded", self.detail)

    def _client_and_login(self, **overrides):
        app = create_app(dataclasses.replace(self.settings, **overrides))
        client = TestClient(app)
        client.__enter__()
        response = client.post("/api/v1/auth/login", json={"username": "forecaster", "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)
        token = {"Authorization": "Bearer " + response.json()["access_token"]}
        self.addCleanup(client.__exit__, None, None, None)
        return client, token

    def test_detail_grade_uses_configured_thresholds_without_changing_metrics(self) -> None:
        dc = self.detail["metrics"]["dc"]
        self.assertEqual(self.detail["accuracy_grade"], grade(dc))
        if dc >= 0.999999:
            self.skipTest("场次 DC 已接近 1，无法用合法阈值构造不同等级")
        custom = (dc + 1e-6, 0.70, 0.50)
        client, token = self._client_and_login(accuracy_grade_thresholds=custom)
        response = client.get(f"/api/v1/forecasts/{self.forecast_id}", headers=token)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["accuracy_grade"], grade(dc, custom))
        self.assertEqual(body["accuracy_grade"], "乙级")
        self.assertNotEqual(body["accuracy_grade"], self.detail["accuracy_grade"])
        self.assertEqual(body["metrics"]["dc"], dc)
        self.assertEqual(body["points"], self.detail["points"])

    def test_monitoring_rolling_window_uses_configured_days(self) -> None:
        dc = self.detail["metrics"]["dc"]
        shanghai_today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        old_utc = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        with closing(connect(self.settings.app_db_path)) as conn:
            conn.execute("UPDATE forecasts SET created_at=? WHERE forecast_id=?", (old_utc, self.forecast_id))
            conn.commit()
        narrow = get_daily_monitoring(str(self.settings.app_db_path), shanghai_today, rolling_days=1)
        wide = get_daily_monitoring(str(self.settings.app_db_path), shanghai_today, rolling_days=7)
        self.assertEqual(narrow["forecast_total"], 0)
        self.assertIsNone(narrow["rolling_dc"])
        self.assertEqual(wide["rolling_dc"], dc)

        client, token = self._client_and_login(monitoring_rolling_days=1)
        response = client.get(f"/api/v1/monitoring/daily?date={shanghai_today.isoformat()}",
                              headers={"Authorization": "Bearer " + self._admin_token(client)})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["rolling_dc"])
        with self.assertRaises(ValueError):
            get_daily_monitoring(str(self.settings.app_db_path), shanghai_today, rolling_days=0)

    def _admin_token(self, client: TestClient) -> str:
        response = client.post("/api/v1/auth/login", json={"username": "inspector", "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["access_token"]


if __name__ == "__main__":
    unittest.main()

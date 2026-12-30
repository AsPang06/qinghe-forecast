"""O2 超警自动判别与预警推送：阈值配置、自动判别、通知投递、查询确认与审计。"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import unittest
import uuid
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_day27 import ModelBackedHttp, workdir  # noqa: E402
from qinghe.notifications import format_wecom_message  # noqa: E402
from qinghe.storage import connect  # noqa: E402
from qinghe.timeutil import now_utc  # noqa: E402
from qinghe.warnings import (  # noqa: E402
    evaluate_forecast_warnings, load_warning_config, validate_warning_config,
)

WARNING_FIELDS = {
    "warning_id", "source_kind", "source_id", "event_id", "forecast_id", "station_code", "metric",
    "level_code", "level_name", "severity", "threshold", "peak_value", "triggered_at",
    "periods_exceeded", "message", "status", "detected_at", "notified_at", "notification_channels",
    "acknowledged_by", "acknowledged_at", "note",
}


class O2WarningTests(ModelBackedHttp):
    def setUp(self) -> None:
        super().setUp()
        self.ops = self.app.state.operations_worker
        self.ops.stop()

    def notifications(self) -> list[dict]:
        with closing(connect(self.settings.app_db_path)) as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM notifications ORDER BY created_at,notification_id")]

    def log_lines(self) -> list[dict]:
        path = Path(self.settings.app_db_path).parent / "notifications.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def run_forecast(self, event_id: str, scheme_name: str = "O2 预警方案"):
        scheme = self.make_active(scheme_name)
        accepted = self.forecast(scheme["scheme_id"], selection={"event_id": event_id}, key=uuid.uuid4().hex)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        detail = self.wait_forecast(accepted.json()["forecast_id"])
        self.assertEqual(detail["task_status"], "succeeded", detail)
        return detail

    def test_forecast_exceedance_creates_warning_notification_and_is_idempotent(self) -> None:
        detail = self.run_forecast("event2")
        fid = detail["forecast_id"]
        points = detail["points"]
        expected_peak = max(point["sim_q_m3s"] for point in points)
        exceed_indices = [index for index, point in enumerate(points) if point["sim_q_m3s"] >= 500.0]
        self.assertGreaterEqual(expected_peak, 500.0, "event2 模拟峰值应超过警戒流量")
        self.assertLess(expected_peak, 900.0, "event2 模拟峰值不应超过保证流量")

        listed = self.client.get("/api/v1/warnings", params={"event_id": "event2"}, headers=self.forecaster)
        self.assertEqual(listed.status_code, 200, listed.text)
        page = listed.json()
        self.assertEqual((page["total"], page["limit"], page["offset"]), (1, 20, 0))
        warning = page["items"][0]
        self.assertEqual(set(warning), WARNING_FIELDS)
        self.assertRegex(warning["warning_id"], r"^FW-[0-9A-F]{16}$")
        self.assertEqual((warning["source_kind"], warning["source_id"], warning["event_id"], warning["forecast_id"]),
                         ("forecast", fid, "event2", fid))
        self.assertEqual((warning["station_code"], warning["metric"], warning["level_code"], warning["level_name"]),
                         ("QH-OUTLET", "flow_m3s", "warning", "警戒流量"))
        self.assertEqual((warning["severity"], warning["threshold"], warning["status"]), ("P1", 500.0, "open"))
        self.assertEqual(warning["peak_value"], expected_peak)
        self.assertEqual(warning["periods_exceeded"], len(exceed_indices))
        self.assertEqual(warning["triggered_at"], points[exceed_indices[0]]["timestamp"])
        self.assertIn("警戒流量", warning["message"])
        self.assertIn("500", warning["message"])
        self.assertIsNone(warning["notified_at"])
        self.assertEqual(warning["notification_channels"], [])
        self.assertIsNone(warning["acknowledged_by"])

        notes = [row for row in self.notifications() if row["event_type"] == "flood_warning"]
        self.assertEqual(len(notes), 1)
        self.assertEqual((notes[0]["entity_type"], notes[0]["entity_id"], notes[0]["status"]),
                         ("flood_warning", warning["warning_id"], "pending"))
        payload = json.loads(notes[0]["payload_json"])
        self.assertEqual(payload["event"], "flood_warning")
        self.assertEqual((payload["warning_id"], payload["level_code"], payload["threshold"], payload["peak_value"]),
                         (warning["warning_id"], "warning", 500.0, expected_peak))

        self.assertEqual(self.ops.run_once()["delivered"], 1)
        delivered = [row for row in self.notifications() if row["event_type"] == "flood_warning"][0]
        self.assertEqual(delivered["status"], "delivered")
        self.assertEqual(json.loads(delivered["delivered_channels_json"]), ["local_log"])
        refreshed = self.client.get("/api/v1/warnings", params={"event_id": "event2"}, headers=self.tokens["chief"]).json()["items"][0]
        self.assertIsNotNone(refreshed["notified_at"])
        self.assertEqual(refreshed["notification_channels"], ["local_log"])
        lines = self.log_lines()
        self.assertEqual([line["payload"]["warning_id"] for line in lines if line["payload"].get("event") == "flood_warning"],
                         [warning["warning_id"]])
        # 再次巡检不重复投递、不重复建预警。
        self.assertEqual(self.ops.run_once()["delivered"], 0)
        self.assertEqual(len(self.log_lines()), len(lines))
        self.assertEqual(self.client.get("/api/v1/warnings", headers=self.tokens["inspector"]).json()["total"], 1)
        # 预警判别不改写原预报与过程线。
        after_detail = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.forecaster).json()
        self.assertEqual(after_detail, detail)

    def test_below_threshold_forecasts_do_not_create_warnings(self) -> None:
        for index, event_id in enumerate(("event1", "event4")):
            detail = self.run_forecast(event_id, f"O2 未超警方案{index}")
            self.assertLess(max(point["sim_q_m3s"] for point in detail["points"]), 500.0)
            page = self.client.get(f"/api/v1/warnings?event_id={event_id}", headers=self.forecaster).json()
            self.assertEqual(page["total"], 0, event_id)
        self.assertEqual([row for row in self.notifications() if row["event_type"] == "flood_warning"], [])

    def test_highest_exceeded_level_and_configured_thresholds(self) -> None:
        config = load_warning_config()
        self.assertEqual([(level["code"], level["threshold"]) for level in config["levels"]],
                         [("warning", 500.0), ("guarantee", 900.0)])
        detail = self.run_forecast("event1", "O2 配置化阈值方案")
        fid = detail["forecast_id"]
        timestamps = [point["timestamp"] for point in detail["points"][:4]]
        with closing(connect(self.settings.app_db_path)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            created = evaluate_forecast_warnings(
                conn, forecast_id=fid, event_id="event1", timestamps=timestamps,
                values=[100.0, 950.0, 899.0, 901.0], detected_at=now_utc(),
            )
            conn.commit()
        self.assertIsNotNone(created)
        self.assertEqual((created["level_code"], created["level_name"], created["threshold"]), ("guarantee", "保证流量", 900.0))
        self.assertEqual((created["peak_value"], created["periods_exceeded"], created["triggered_at"]),
                         (950.0, 2, timestamps[1]))
        self.assertEqual(self.client.get("/api/v1/warnings", headers=self.admin).json()["total"], 1)

        # 改配置不改代码：临时配置文件阈值 200 使 event1（峰值约 270）触发预警。
        temp_dir = workdir("O2Config")
        try:
            custom = temp_dir / "thresholds.yaml"
            custom.write_text(
                "schema_version: 1\nname: custom\nstation_code: QH-OUTLET\nmetric: flow_m3s\nunit: m3/s\n"
                "levels:\n  - code: warning\n    name: 警戒流量\n    threshold: 200.0\n    severity: P1\n    message: 自定义阈值预警\n",
                encoding="utf-8",
            )
            custom_config = load_warning_config(custom)
            self.assertEqual(custom_config["levels"][0]["threshold"], 200.0)
            scheme = self.make_active("O2 自定义阈值方案")
            previous = os.environ.get("QINGHE_WARNING_THRESHOLDS_PATH")
            os.environ["QINGHE_WARNING_THRESHOLDS_PATH"] = str(custom)
            try:
                accepted = self.forecast(scheme["scheme_id"], selection={"event_id": "event1"}, key=uuid.uuid4().hex)
                self.assertEqual(accepted.status_code, 202, accepted.text)
                custom_detail = self.wait_forecast(accepted.json()["forecast_id"])
                self.assertEqual(custom_detail["task_status"], "succeeded", custom_detail)
            finally:
                if previous is None:
                    os.environ.pop("QINGHE_WARNING_THRESHOLDS_PATH", None)
                else:
                    os.environ["QINGHE_WARNING_THRESHOLDS_PATH"] = previous
            custom_page = self.client.get(
                "/api/v1/warnings", params={"event_id": "event1"}, headers=self.forecaster
            ).json()
            custom_warnings = [item for item in custom_page["items"] if item["forecast_id"] == custom_detail["forecast_id"]]
            self.assertEqual(len(custom_warnings), 1)
            self.assertEqual((custom_warnings[0]["threshold"], custom_warnings[0]["level_code"]), (200.0, "warning"))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_invalid_warning_config_is_rejected(self) -> None:
        base = {
            "schema_version": 1, "name": "bad", "station_code": "QH-OUTLET",
            "metric": "flow_m3s", "unit": "m3/s",
            "levels": [{"code": "warning", "name": "警戒流量", "threshold": 500.0, "severity": "P1"}],
        }
        bad_cases = [
            {**base, "schema_version": 2},
            {**base, "metric": "water_level"},
            {**base, "levels": []},
            {**base, "levels": [{"code": "warning", "name": "警戒", "threshold": 0}]},
            {**base, "levels": [
                {"code": "warning", "name": "警戒", "threshold": 500.0},
                {"code": "guarantee", "name": "保证", "threshold": 400.0},
            ]},
            {**base, "levels": [
                {"code": "warning", "name": "警戒", "threshold": 500.0},
                {"code": "warning", "name": "重复", "threshold": 900.0},
            ]},
        ]
        for doc in bad_cases:
            with self.assertRaises(ValueError):
                validate_warning_config(doc)

    def test_warning_ack_rbac_idempotent_audited_and_immutable(self) -> None:
        detail = self.run_forecast("event2", "O2 确认流程方案")
        warning = self.client.get("/api/v1/warnings", headers=self.tokens["inspector"]).json()["items"][0]
        warning_id = warning["warning_id"]
        url = f"/api/v1/warnings/{warning_id}/acknowledge"
        self.assertEqual(self.client.get("/api/v1/warnings").status_code, 401)
        for role in ("admin", "chief", "inspector"):
            self.assertEqual(self.client.get("/api/v1/warnings", headers=self.tokens[role]).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/warnings?limit=0", headers=self.tokens["inspector"]).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/warnings?status=bogus", headers=self.tokens["inspector"]).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/warnings?source_kind=other", headers=self.tokens["inspector"]).status_code, 422)

        key = uuid.uuid4().hex
        for role in ("forecaster", "admin", "chief"):
            denied = self.client.post(url, json={}, headers={**self.tokens[role], "Idempotency-Key": key})
            self.assertEqual(denied.status_code, 403, denied.text)
        invalid = self.client.post(url, json={"note": "x" * 501}, headers={**self.tokens["inspector"], "Idempotency-Key": key})
        self.assertEqual(invalid.status_code, 422, invalid.text)
        extra = self.client.post(url, json={"note": "ok", "extra": 1}, headers={**self.tokens["inspector"], "Idempotency-Key": key})
        self.assertEqual(extra.status_code, 422, extra.text)
        missing_key = self.client.post(url, json={}, headers=self.tokens["inspector"])
        self.assertEqual(missing_key.status_code, 422)
        missing = self.client.post(
            "/api/v1/warnings/FW-MISSING/acknowledge", json={},
            headers={**self.tokens["inspector"], "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(missing.status_code, 404)

        good = self.client.post(
            url, json={"note": "  已确认警戒流量超阈值，转入值守跟踪。  "},
            headers={**self.tokens["inspector"], "Idempotency-Key": key},
        )
        self.assertEqual(good.status_code, 200, good.text)
        body = good.json()
        self.assertEqual(set(body), WARNING_FIELDS)
        self.assertEqual((body["warning_id"], body["status"], body["acknowledged_by"], body["note"]),
                         (warning_id, "acknowledged", "usr_inspector_01", "已确认警戒流量超阈值，转入值守跟踪。"))
        self.assertIsNotNone(body["acknowledged_at"])
        for field in ("forecast_id", "event_id", "level_code", "threshold", "peak_value", "detected_at", "message"):
            self.assertEqual(body[field], warning[field])
        replay = self.client.post(
            url, json={"note": "已确认警戒流量超阈值，转入值守跟踪。"},
            headers={**self.tokens["inspector"], "Idempotency-Key": key},
        )
        self.assertEqual((replay.status_code, replay.json()), (200, body))
        reused = self.client.post(
            url, json={"note": "另一条备注"}, headers={**self.tokens["inspector"], "Idempotency-Key": key}
        )
        self.assertEqual((reused.status_code, reused.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))
        again = self.client.post(
            url, json={"note": "再次确认"}, headers={**self.tokens["inspector"], "Idempotency-Key": uuid.uuid4().hex}
        )
        self.assertEqual((again.status_code, again.json()["error"]["code"]), (409, "STATE_CONFLICT"))

        audits = self.client.get(
            "/api/v1/audit-logs?action=FLOOD_WARNING_ACKNOWLEDGED", headers=self.admin
        ).json()
        self.assertEqual(audits["total"], 1)
        audit = audits["items"][0]
        self.assertEqual((audit["entity_type"], audit["entity_id"], audit["from_state"], audit["to_state"]),
                         ("flood_warning", warning_id, "open", "acknowledged"))
        self.assertEqual(audit["reason"], body["note"])
        with closing(connect(self.settings.app_db_path)) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM flood_warnings WHERE warning_id=?", (warning_id,))
            conn.rollback()
            row = conn.execute("SELECT * FROM flood_warnings WHERE warning_id=?", (warning_id,)).fetchone()
            self.assertEqual((row["status"], row["acknowledged_by"]), ("acknowledged", "usr_inspector_01"))
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{detail['forecast_id']}", headers=self.forecaster).json(), detail)

    def test_wecom_message_contains_recognizable_warning_details(self) -> None:
        text = format_wecom_message({
            "event": "flood_warning", "warning_id": "FW-1234567890ABCDEF", "event_id": "event2",
            "station_code": "QH-OUTLET", "level_code": "warning", "level_name": "警戒流量",
            "threshold": 500.0, "peak_value": 869.46, "periods_exceeded": 5,
            "triggered_at": "2023-06-28T06:00:00+08:00", "detected_at": "2026-12-30T00:00:00Z",
        })
        self.assertIn("超警预警", text)
        self.assertIn("警戒流量", text)
        self.assertIn("500", text)
        self.assertIn("869.46", text)
        self.assertIn("event2", text)


if __name__ == "__main__":
    unittest.main()

"""业务闭环阶段验收：复核签发/只读更正链、告警确认、监控、通知送达与重试。"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import threading
import unittest
import uuid
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_day27 import Day27Http, ModelBackedHttp  # noqa: E402
from qinghe.notifications import dispatch_notifications, format_wecom_message, redact_wecom_url  # noqa: E402
from qinghe.storage import connect  # noqa: E402
from qinghe.timeutil import canonical_json, now_utc, parse_json  # noqa: E402

PRODUCT_FIELDS = {
    "product_id", "forecast_id", "issued_by", "issued_at", "opinion",
    "content_sha256", "supersedes_product_id", "content", "immutable",
}
CONTENT_FIELDS = {
    "basin_id", "scheme_id", "scheme_revision", "forecast_kind", "versions", "snapshot",
    "points", "metrics", "issued_by", "issued_at", "opinion", "supersedes_product_id",
}


class Day28Http(Day27Http):
    """手动驱动巡检周期，避免后台线程与失败重试断言竞态。"""

    def setUp(self) -> None:
        super().setUp()
        self.ops = self.app.state.operations_worker
        self.ops.stop()

    def issue(self, forecast_id: str, *, opinion: str = "审核通过，同意签发。", target: str | None = None, key: str | None = None):
        payload = {"opinion": opinion}
        if target is not None:
            payload["supersedes_product_id"] = target
        return self.client.post(
            f"/api/v1/forecasts/{forecast_id}/issue", json=payload,
            headers={**self.tokens["chief"], "Idempotency-Key": key or uuid.uuid4().hex},
        )

    def notifications(self) -> list[dict]:
        with closing(connect(self.settings.app_db_path)) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM notifications ORDER BY created_at,notification_id")]

    def log_lines(self) -> list[dict]:
        path = Path(self.settings.app_db_path).parent / "notifications.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


class ModelBackedDay28(Day28Http, ModelBackedHttp):
    pass


class ProductWorkflowTests(ModelBackedDay28):
    def ready(self) -> tuple[dict, dict]:
        scheme = self.make_active()
        accepted = self.forecast(scheme["scheme_id"], key=uuid.uuid4().hex)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        fc = self.wait_forecast(accepted.json()["forecast_id"])
        self.assertEqual(fc["task_status"], "succeeded", fc)
        return scheme, fc

    def test_return_is_chiefs_draft_only_idempotent_and_preserves_trace(self) -> None:
        _, fc = self.ready()
        fid = fc["forecast_id"]
        url = f"/api/v1/forecasts/{fid}/return"
        key = uuid.uuid4().hex
        for role in ("forecaster", "admin", "inspector"):
            denied = self.client.post(url, json={"opinion": "核对输入后重做"}, headers={**self.tokens[role], "Idempotency-Key": key})
            self.assertEqual(denied.status_code, 403, denied.text)
        for bad in ({"opinion": " "}, {"opinion": "x"}, {}, {"opinion": "合格意见", "unexpected": 1}):
            invalid = self.client.post(url, json=bad, headers={**self.tokens["chief"], "Idempotency-Key": key})
            self.assertEqual(invalid.status_code, 422, invalid.text)
        good = self.client.post(url, json={"opinion": "  峰现时间需核对，退回重做。  "}, headers={**self.tokens["chief"], "Idempotency-Key": key})
        self.assertEqual(good.status_code, 200, good.text)
        body = good.json()
        self.assertEqual(set(body), {"forecast_id", "publish_status", "opinion", "reviewed_by", "reviewed_at", "audit_id", "request_id"})
        self.assertEqual((body["forecast_id"], body["publish_status"], body["reviewed_by"]), (fid, "returned", "usr_chief_01"))
        self.assertEqual(body["opinion"], "峰现时间需核对，退回重做。")
        replay = self.client.post(url, json={"opinion": body["opinion"]}, headers={**self.tokens["chief"], "Idempotency-Key": key})
        self.assertEqual((replay.status_code, replay.json()), (200, body))
        changed = self.client.post(url, json={"opinion": "另一个意见"}, headers={**self.tokens["chief"], "Idempotency-Key": key})
        self.assertEqual((changed.status_code, changed.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))
        again = self.client.post(url, json={"opinion": "再次退回"}, headers={**self.tokens["chief"], "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual((again.status_code, again.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        detail = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.chief_header())
        self.assertEqual(detail.json()["points"], fc["points"], "退回不得改数值或删除过程线")
        audits = self.client.get("/api/v1/audit-logs?action=FORECAST_RETURNED", headers=self.admin).json()["items"]
        self.assertEqual(len(audits), 1)
        audit = audits[0]
        self.assertEqual((audit["entity_type"], audit["entity_id"], audit["from_state"], audit["to_state"]), ("forecast", fid, "draft", "returned"))
        self.assertEqual(audit["reason"], body["opinion"])
        self.assertEqual(audit["audit_id"], body["audit_id"])
        blocked = self.issue(fid)
        self.assertEqual((blocked.status_code, blocked.json()["error"]["code"]), (409, "STATE_CONFLICT"))

    def chief_header(self) -> dict[str, str]:
        return self.tokens["chief"]

    def test_issue_freezes_content_is_idempotent_immutable_and_notifies_atomically(self) -> None:
        scheme, fc = self.ready()
        fid = fc["forecast_id"]
        missing = self.client.get(f"/api/v1/forecasts/{fid}/product", headers=self.tokens["forecaster"])
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (409, "PRODUCT_NOT_ISSUED"))
        for role in ("forecaster", "admin", "inspector"):
            denied = self.client.post(
                f"/api/v1/forecasts/{fid}/issue", json={"opinion": "审核通过同意签发"},
                headers={**self.tokens[role], "Idempotency-Key": uuid.uuid4().hex},
            )
            self.assertEqual(denied.status_code, 403, denied.text)
        key = uuid.uuid4().hex
        opinion = "审核通过同意签发"
        issued = self.issue(fid, opinion=opinion, key=key)
        self.assertEqual(issued.status_code, 201, issued.text)
        product = issued.json()
        self.assertEqual(set(product), PRODUCT_FIELDS)
        self.assertEqual(set(product["content"]), CONTENT_FIELDS)
        self.assertTrue(product["product_id"].startswith("prd_"))
        self.assertEqual((product["forecast_id"], product["issued_by"], product["immutable"], product["supersedes_product_id"]),
                         (fid, "usr_chief_01", True, None))
        self.assertEqual(issued.headers["location"], f"/api/v1/products/{product['product_id']}")
        self.assertEqual(product["content_sha256"], hashlib.sha256(canonical_json(product["content"]).encode("utf-8")).hexdigest())
        self.assertEqual(product["content"]["points"], fc["points"])
        self.assertEqual(product["content"]["metrics"], fc["metrics"])
        self.assertEqual(product["content"]["versions"], fc["versions"])
        self.assertEqual(product["content"]["snapshot"], fc["snapshot"])
        self.assertEqual((product["content"]["basin_id"], product["content"]["issued_by"], product["content"]["issued_at"]),
                         ("qinghe", "usr_chief_01", product["issued_at"]))
        self.assertEqual(product["content"]["opinion"], opinion)
        fetched = self.client.get(f"/api/v1/products/{product['product_id']}", headers=self.tokens["admin"])
        by_forecast = self.client.get(f"/api/v1/forecasts/{fid}/product", headers=self.tokens["inspector"])
        self.assertEqual((fetched.status_code, fetched.json()), (200, product))
        self.assertEqual(by_forecast.json(), product)
        self.assertEqual(self.client.get("/api/v1/products/prd_missing", headers=self.tokens["chief"]).status_code, 404)
        replay = self.issue(fid, opinion=opinion, key=key)
        self.assertEqual((replay.status_code, replay.json()), (201, product), "即使链尾变化，同一幂等键也必须返回原结果")
        conflict = self.issue(fid, opinion="换一个意见")
        self.assertEqual((conflict.status_code, conflict.json()["error"]["code"]), (409, "PRODUCT_ALREADY_EXISTS"))
        self.assertEqual(conflict.json()["error"].get("details", {}).get("product_id"), product["product_id"])
        detail = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.tokens["chief"]).json()
        self.assertEqual(detail["publish_status"], "issued")
        audits = self.client.get("/api/v1/audit-logs?action=PRODUCT_ISSUED", headers=self.admin).json()["items"]
        self.assertEqual(len(audits), 1)
        self.assertEqual((audits[0]["entity_type"], audits[0]["entity_id"], audits[0]["reason"], audits[0]["from_state"], audits[0]["to_state"]),
                         ("product", product["product_id"], opinion, "draft", "issued"))
        # 已签发记录由数据库触发器拒绝修改/删除，而非仅 UI 隐藏按钮。
        with closing(connect(self.settings.app_db_path)) as conn:
            before = conn.execute("SELECT * FROM products WHERE product_id=?", (product["product_id"],)).fetchone()
            for sql in ("UPDATE products SET opinion='篡改' WHERE product_id=?", "DELETE FROM products WHERE product_id=?"):
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(sql, (product["product_id"],))
                conn.rollback()
            after = conn.execute("SELECT * FROM products WHERE product_id=?", (product["product_id"],)).fetchone()
            self.assertEqual(dict(before), dict(after))
        # 产品、审计、通知入箱同一事务；本地日志仅由真实投递动作追加。
        pending = [row for row in self.notifications() if row["event_type"] == "product_issued"]
        self.assertEqual(len(pending), 1)
        self.assertEqual((pending[0]["event_type"], pending[0]["entity_id"], pending[0]["status"], pending[0]["attempts"]),
                         ("product_issued", product["product_id"], "pending", 0))
        product_lines = lambda: [line for line in self.log_lines() if line["payload"]["event"] == "product_issued"]
        self.assertEqual(product_lines(), [])
        self.assertGreaterEqual(self.ops.run_once()["delivered"], 1)
        delivered = [row for row in self.notifications() if row["event_type"] == "product_issued"][0]
        self.assertEqual((delivered["status"], delivered["attempts"], parse_json(delivered["delivered_channels_json"])),
                         ("delivered", 1, ["local_log"]))
        self.assertIsNotNone(delivered["delivered_at"])
        lines = product_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0]["channel"], lines[0]["payload"]["event"], lines[0]["payload"]["product_id"]),
                         ("local_log", "product_issued", product["product_id"]))
        self.assertEqual(self.ops.run_once()["delivered"], 0, "同一通知不得重复投递")
        self.assertEqual(len(product_lines()), 1)

    def test_correction_appends_only_one_readable_chain_tail(self) -> None:
        scheme, first = self.ready()
        p1r = self.issue(first["forecast_id"], opinion="首次签发，同意发布。")
        self.assertEqual(p1r.status_code, 201, p1r.text)
        p1 = p1r.json()
        second = self.wait_forecast(self.forecast(scheme["scheme_id"], key=uuid.uuid4().hex).json()["forecast_id"])
        k2 = uuid.uuid4().hex
        p2r = self.issue(second["forecast_id"], opinion="更正洪峰流量与峰现说明。", target=p1["product_id"], key=k2)
        self.assertEqual(p2r.status_code, 201, p2r.text)
        p2 = p2r.json()
        self.assertEqual((p2["supersedes_product_id"], p2["content"]["supersedes_product_id"]), (p1["product_id"], p1["product_id"]))
        self.assertNotEqual(p2["content_sha256"], p1["content_sha256"])
        self.assertEqual(p2["content"]["issued_at"], p2["issued_at"])
        self.assertEqual(self.client.get(f"/api/v1/products/{p1['product_id']}", headers=self.tokens["chief"]).json(), p1)
        self.assertEqual(self.client.get(f"/api/v1/products/{p2['product_id']}", headers=self.tokens["chief"]).json(), p2)
        replay = self.issue(second["forecast_id"], opinion="更正洪峰流量与峰现说明。", target=p1["product_id"], key=k2)
        self.assertEqual((replay.status_code, replay.json()), (201, p2))
        third = self.wait_forecast(self.forecast(scheme["scheme_id"], key=uuid.uuid4().hex).json()["forecast_id"])
        stale = self.issue(third["forecast_id"], target=p1["product_id"])
        self.assertEqual((stale.status_code, stale.json()["error"]["code"]), (409, "PRODUCT_ALREADY_SUPERSEDED"))
        self.assertEqual(stale.json()["error"]["details"]["current_product_id"], p2["product_id"])
        missing = self.issue(third["forecast_id"], target="prd_nonexistent")
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (404, "RESOURCE_NOT_FOUND"))
        same = self.issue(second["forecast_id"], target=p2["product_id"])
        self.assertEqual(same.status_code, 409)
        self.assertEqual(same.json()["error"]["code"], "CORRECTION_TARGET_INVALID")
        self.assertEqual(same.json()["error"]["details"]["reason"], "same_forecast")
        p3r = self.issue(third["forecast_id"], opinion="依据复核意见更正到最新链尾。", target=p2["product_id"])
        self.assertEqual(p3r.status_code, 201, p3r.text)
        p3 = p3r.json()
        self.assertEqual((p3["supersedes_product_id"], p3["content"]["supersedes_product_id"]), (p2["product_id"], p2["product_id"]))
        audits = self.client.get("/api/v1/audit-logs?action=PRODUCT_CORRECTION_ISSUED", headers=self.admin).json()["items"]
        self.assertEqual({item["entity_id"] for item in audits}, {p2["product_id"], p3["product_id"]})
        with closing(connect(self.settings.app_db_path)) as conn:
            rows = [dict(r) for r in conn.execute("SELECT product_id,content_sha256,content_json,supersedes_product_id,audit_id FROM products ORDER BY issued_at,product_id").fetchall() if r["product_id"] in {p1["product_id"], p2["product_id"]}]
        self.assertEqual(len(rows), 2)
        for row, original in zip(rows, (p1, p2)):
            if row["product_id"] == original["product_id"]:
                self.assertEqual(row["content_sha256"], original["content_sha256"])
                self.assertEqual(parse_json(row["content_json"]), original["content"])
        self.assertGreaterEqual(self.ops.run_once()["delivered"], 3)
        product_lines = [line["payload"] for line in self.log_lines() if line["payload"]["event"] == "product_issued"]
        self.assertEqual(len(product_lines), 3)
        self.assertEqual({line["corrected"] for line in product_lines}, {False, True})

    def test_unresolved_p1_on_accepted_input_blocks_and_ack_unblocks(self) -> None:
        _, fc = self.ready()
        with closing(connect(self.settings.app_db_path)) as conn:
            # 把演练告警显式挂到已验收的黄金输入批次。
            conn.execute(
                """INSERT OR IGNORE INTO qc_alerts(alert_id,batch_id,event_id,obs_time,station_code,column_name,rule_code,severity,message,status,detected_at,notification_channels)
                   SELECT 'QA-day28-block',batch_id,event_id,'2023-06-22T00:00:00+08:00','QH-OUTLET','实测流量Q','missing_value','P1',
                          '验收阻断演练：关键站缺测','open',?,'[]'
                   FROM data_batches WHERE source_name='golden/event1.csv' LIMIT 1""",
                (now_utc(),),
            )
            conn.commit()
        blocked = self.issue(fc["forecast_id"])
        self.assertEqual((blocked.status_code, blocked.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        details = blocked.json()["error"]["details"]
        self.assertEqual(details["reason"], "unresolved_p1_alerts")
        self.assertIn("QA-day28-block", details["alert_ids"])
        ack = self.client.post(
            "/api/v1/qc/alerts/QA-day28-block/acknowledge", json={"note": "已核对关键站补测记录"},
            headers={**self.tokens["inspector"], "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(ack.status_code, 200, ack.text)
        issued = self.issue(fc["forecast_id"])
        self.assertEqual(issued.status_code, 201, issued.text)

    def test_daily_monitoring_rolls_up_real_forecast(self) -> None:
        self.ready()
        today = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
        self.assertEqual(self.client.get(f"/api/v1/monitoring/daily?date={today}", headers=self.tokens["forecaster"]).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/monitoring/daily", headers=self.tokens["inspector"]).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/monitoring/daily?date=2026-02-30", headers=self.tokens["inspector"]).status_code, 422)
        for role in ("inspector", "admin"):
            result = self.client.get(f"/api/v1/monitoring/daily?date={today}", headers=self.tokens[role])
            self.assertEqual(result.status_code, 200, result.text)
            body = result.json()
            self.assertEqual(set(body), {"date", "timezone", "data_arrival_rate", "missing_count", "forecast_total", "forecast_succeeded", "forecast_success_rate", "avg_duration_ms", "rolling_dc", "generated_at"})
            self.assertEqual((body["date"], body["timezone"]), (today, "Asia/Shanghai"))
            self.assertGreaterEqual(body["forecast_total"], 1)
            self.assertEqual(body["forecast_succeeded"], body["forecast_total"])
            self.assertEqual(body["forecast_success_rate"], 1.0)
            self.assertGreaterEqual(body["avg_duration_ms"], 0.0)
        # 质量收口阶段水量平衡修复后 event1 的 DC 由 0.999738048391094 微降至该值。
        self.assertAlmostEqual(body["rolling_dc"], 0.9997330895237562, places=10)
        empty = self.client.get("/api/v1/monitoring/daily?date=1999-01-01", headers=self.tokens["inspector"]).json()
        self.assertEqual((empty["forecast_total"], empty["forecast_succeeded"], empty["forecast_success_rate"], empty["avg_duration_ms"], empty["rolling_dc"]),
                         (0, 0, None, None, None))


class AlertAndMonitoringTests(Day28Http):
    def test_notifications_for_open_alerts_deliver_once_and_record_real_channels(self) -> None:
        self.ops.run_once()
        with closing(connect(self.settings.app_db_path)) as conn:
            alerts = [dict(r) for r in conn.execute("SELECT * FROM qc_alerts ORDER BY alert_id")]
            notes = [dict(r) for r in conn.execute("SELECT * FROM notifications WHERE event_type='qc_alert'")]
        self.assertGreater(len(alerts), 0)
        self.assertEqual({n["entity_id"] for n in notes}, {a["alert_id"] for a in alerts})
        self.assertTrue(all(n["status"] == "delivered" and parse_json(n["delivered_channels_json"]) == ["local_log"] for n in notes))
        self.assertTrue(all(a["notified_at"] is not None and parse_json(a["notification_channels"]) == ["local_log"] for a in alerts))
        lines = self.log_lines()
        self.assertCountEqual([line["payload"]["alert_id"] for line in lines], [a["alert_id"] for a in alerts])
        self.ops.run_once()
        self.assertEqual(len(self.log_lines()), len(lines))
        self.assertEqual(len(self.notifications()), len(notes))

    def test_alert_ack_is_inspector_only_idempotent_audited_and_keeps_data(self) -> None:
        alert = self.client.get("/api/v1/qc/alerts?status=open&limit=1", headers=self.tokens["inspector"]).json()["items"][0]
        alert_id = alert["alert_id"]
        url = f"/api/v1/qc/alerts/{alert_id}/acknowledge"
        with closing(connect(self.settings.app_db_path)) as conn:
            observations_before = conn.execute("SELECT COUNT(*),SUM(value) FROM observations").fetchone()
            alert_before = dict(conn.execute("SELECT * FROM qc_alerts WHERE alert_id=?", (alert_id,)).fetchone())
        key = uuid.uuid4().hex
        for role in ("forecaster", "admin", "chief"):
            denied = self.client.post(url, json={}, headers={**self.tokens[role], "Idempotency-Key": key})
            self.assertEqual(denied.status_code, 403, denied.text)
        for bad in ({"note": "x" * 501}, {"note": "备注", "extra": 1}):
            invalid = self.client.post(url, json=bad, headers={**self.tokens["inspector"], "Idempotency-Key": key})
            self.assertEqual(invalid.status_code, 422, invalid.text)
        self.assertEqual(self.client.post("/api/v1/qc/alerts/not-there/acknowledge", json={}, headers={**self.tokens["inspector"], "Idempotency-Key": key}).status_code, 404)
        good = self.client.post(url, json={"note": "  已核对原始记录，属通信重传。  "}, headers={**self.tokens["inspector"], "Idempotency-Key": key})
        self.assertEqual(good.status_code, 200, good.text)
        body = good.json()
        self.assertEqual(set(body), set(alert))
        self.assertEqual((body["alert_id"], body["status"], body["acknowledged_by"], body["note"]), (alert_id, "acknowledged", "usr_inspector_01", "已核对原始记录，属通信重传。"))
        self.assertIsNotNone(body["acknowledged_at"])
        for field in ("batch_id", "event_id", "obs_time", "station_code", "rule_code", "severity", "message", "detected_at", "notified_at", "notification_channels"):
            self.assertEqual(body[field], alert[field])
        self.assertEqual(self.client.post(url, json={"note": "已核对原始记录，属通信重传。"}, headers={**self.tokens["inspector"], "Idempotency-Key": key}).json(), body)
        changed = self.client.post(url, json={"note": "不同备注"}, headers={**self.tokens["inspector"], "Idempotency-Key": key})
        self.assertEqual((changed.status_code, changed.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))
        again = self.client.post(url, json={}, headers={**self.tokens["inspector"], "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual((again.status_code, again.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        audits = self.client.get("/api/v1/audit-logs?action=QC_ALERT_ACKNOWLEDGED", headers=self.admin).json()["items"]
        self.assertEqual(len(audits), 1)
        audit = audits[0]
        self.assertEqual((audit["entity_type"], audit["entity_id"], audit["from_state"], audit["to_state"], audit["reason"]),
                         ("qc_alert", alert_id, "open", "acknowledged", "已核对原始记录，属通信重传。"))
        with closing(connect(self.settings.app_db_path)) as conn:
            after = dict(conn.execute("SELECT * FROM qc_alerts WHERE alert_id=?", (alert_id,)).fetchone())
            observations_after = conn.execute("SELECT COUNT(*),SUM(value) FROM observations").fetchone()
        self.assertEqual(observations_before, observations_after)
        for field in ("batch_id", "obs_time", "station_code", "rule_code", "severity", "message", "detected_at"):
            self.assertEqual(after[field], alert_before[field])
        self.assertEqual((after["status"], after["acknowledged_by"], after["note"]), ("acknowledged", "usr_inspector_01", "已核对原始记录，属通信重传。"))

    def test_daily_monitoring_uses_local_day_boundaries_and_counts_missing(self) -> None:
        tz = ZoneInfo("Asia/Shanghai")
        day = datetime.now(timezone.utc).astimezone(tz).date()
        midnight = datetime(day.year, day.month, day.day, tzinfo=tz)
        with closing(connect(self.settings.app_db_path)) as conn:
            batch = conn.execute("SELECT batch_id,event_id FROM data_batches WHERE status='passed' LIMIT 1").fetchone()
            start_row = conn.execute("SELECT COALESCE(MAX(row_no),0) FROM observations WHERE batch_id=?", (batch["batch_id"],)).fetchone()[0] + 1
            moments = [midnight - timedelta(minutes=1), midnight, midnight + timedelta(hours=1), midnight + timedelta(hours=2), midnight + timedelta(hours=3), midnight + timedelta(days=1)]
            quality = [("observed", "passed", 14.2), ("observed", "passed", 20.0), ("observed", "warning", 21.5), ("missing", "rejected", -999.0), ("suspect", "rejected", -2.0), ("observed", "passed", 99.0)]
            for offset, (value_status, qc_status, value) in enumerate(zip([q[0] for q in quality], [q[1] for q in quality], [q[2] for q in quality])):
                conn.execute("INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?)", (
                    batch["batch_id"], batch["event_id"], start_row + offset, moments[offset].isoformat(timespec="seconds"),
                    "QH-OUTLET", value, value_status, qc_status, str(value),
                ))
            conn.commit()
        result = self.client.get(f"/api/v1/monitoring/daily?date={day.isoformat()}", headers=self.tokens["inspector"])
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        # 六条中恰有两条落在本地业务日（午夜含，次日午夜不含）。
        self.assertEqual((body["missing_count"], body["data_arrival_rate"]), (1, 0.5))
        self.assertEqual((body["forecast_total"], body["forecast_succeeded"], body["forecast_success_rate"], body["rolling_dc"]), (0, 0, None, None))


class InboxAndNotificationTests(Day28Http):
    def test_qc_inbox_quarantine_alert_notify_dedupe_and_priority_isolation(self) -> None:
        sample_dir = ROOT / "tests" / "data" / "qc"
        source = sample_dir / "event1_缺测.csv"
        self.ops.inbox_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, self.ops.inbox_dir / "event1_缺测.csv")
        result = self.ops.run_once()
        self.assertGreaterEqual(result["imported"], 1)
        with closing(connect(self.settings.app_db_path)) as conn:
            batches = [dict(r) for r in conn.execute("SELECT * FROM data_batches WHERE source_name='inbox/event1'")]
            self.assertEqual(len(batches), 1)
            batch = batches[0]
            self.assertEqual((batch["event_id"], batch["status"], batch["imported_by"]), ("event1", "quarantined", "qc-inbox"))
            self.assertGreater(batch["alert_count"], 0)
            alerts = [dict(r) for r in conn.execute("SELECT * FROM qc_alerts WHERE batch_id=?", (batch["batch_id"],))]
            self.assertEqual(len(alerts), batch["alert_count"])
            self.assertTrue(any(a["rule_code"] == "missing_value" for a in alerts))
            self.assertTrue(all(a["severity"] == "P1" and a["status"] == "open" for a in alerts))
            self.assertTrue(all(a["notified_at"] is not None and parse_json(a["notification_channels"]) == ["local_log"] for a in alerts))
            notes = [dict(r) for r in conn.execute("SELECT * FROM notifications WHERE entity_type='qc_alert' AND entity_id IN (%s)" % ",".join("?" for _ in alerts), [a["alert_id"] for a in alerts])]
            self.assertEqual(len(notes), len(alerts))
            self.assertTrue(all(n["event_type"] == "qc_alert" and n["status"] == "delivered" for n in notes))
            counts_before = (len(batches), len(alerts), len(notes))
        # 重复检测不再告警/通知；同名同内容重复投放由批次摘要幂等吸收。
        started = self.ops._seen["event1_缺测.csv"]
        self.assertEqual(self.ops.run_once()["imported"], 0)
        shutil.copyfile(source, self.ops.inbox_dir / "event1_缺测-重传.csv")
        self.ops.run_once()
        with closing(connect(self.settings.app_db_path)) as conn:
            after = (conn.execute("SELECT COUNT(*) FROM data_batches WHERE source_name='inbox/event1'").fetchone()[0],
                     conn.execute("SELECT COUNT(*) FROM qc_alerts WHERE batch_id=?", (batch["batch_id"],)).fetchone()[0],
                     conn.execute("SELECT COUNT(*) FROM notifications WHERE entity_type='qc_alert' AND entity_id IN (%s)" % ",".join("?" for _ in alerts), [a["alert_id"] for a in alerts]).fetchone()[0])
        self.assertEqual(after, counts_before)
        # 隔离来报与黄金输入不同批次，不能误阻断已验收输入的预报签发。
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM qc_alerts WHERE batch_id=? AND status='open'", (batch["batch_id"],)).fetchone()[0], len(alerts))
            linked = conn.execute("SELECT COUNT(*) FROM qc_alerts q JOIN data_batches b ON b.batch_id=q.batch_id WHERE q.alert_id IN (%s) AND b.source_name LIKE 'golden/%%' AND q.status='open' AND q.severity='P1'" % ",".join("?" for _ in alerts), [a["alert_id"] for a in alerts]).fetchone()[0]
            self.assertEqual(linked, 0)
        self.assertEqual(started[1], source.stat().st_size)

    def test_partial_webhook_failure_is_not_delivered_then_retry_without_local_duplicate(self) -> None:
        received: list[dict] = []
        baseline_log_count = len(self.log_lines())

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                received.append(json.loads(self.rfile.read(length)))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            payload = {"event": "qc_alert", "alert_id": "QA-retry-day28"}
            with closing(connect(self.settings.app_db_path)) as conn:
                conn.execute("""INSERT INTO notifications(notification_id,event_type,entity_type,entity_id,payload_json,created_at,status)
                                VALUES('ntf_day28_retry','qc_alert','qc_alert','QA-retry-day28',?,?,'pending')""", (canonical_json(payload), now_utc()))
                conn.commit()
            bad = replace(self.settings, notification_webhook_url="http://127.0.0.1:1/unreachable", notification_retry_seconds=30.0, notification_webhook_timeout_seconds=0.25)
            self.assertEqual(dispatch_notifications(bad), {"delivered": 0, "failed": 1})
            with closing(connect(self.settings.app_db_path)) as conn:
                row = dict(conn.execute("SELECT * FROM notifications WHERE notification_id='ntf_day28_retry'").fetchone())
            self.assertEqual((row["status"], row["attempts"], row["delivered_at"], parse_json(row["delivered_channels_json"])), ("failed", 1, None, ["local_log"]))
            self.assertTrue(row["last_error"].startswith("webhook:"), row["last_error"])
            self.assertNotIn("unreachable", row["last_error"], "错误摘要不记录凭据或完整地址")
            self.assertIsNotNone(row["next_attempt_at"])
            # 未到重试时间不动作；本地渠道不会重复落盘。
            self.assertEqual(dispatch_notifications(bad), {"delivered": 0, "failed": 0})
            self.assertEqual(len(self.log_lines()), baseline_log_count + 1)
            self.assertEqual(self.log_lines()[-1]["payload"], payload)
            good = replace(self.settings, notification_webhook_url=f"http://127.0.0.1:{server.server_port}/notify", notification_retry_seconds=0.5, notification_webhook_timeout_seconds=0.5)
            # 模拟重试时钟到期；生产环境由下一巡检周期自然触发。
            with closing(connect(self.settings.app_db_path)) as conn:
                conn.execute("UPDATE notifications SET next_attempt_at=? WHERE notification_id='ntf_day28_retry'", (now_utc(),))
                conn.commit()
            self.assertEqual(dispatch_notifications(good), {"delivered": 1, "failed": 0})
            with closing(connect(self.settings.app_db_path)) as conn:
                row = dict(conn.execute("SELECT * FROM notifications WHERE notification_id='ntf_day28_retry'").fetchone())
            self.assertEqual((row["status"], row["attempts"], parse_json(row["delivered_channels_json"])), ("delivered", 2, ["local_log", "webhook"]))
            self.assertIsNotNone(row["delivered_at"])
            self.assertIsNone(row["last_error"])
            self.assertIsNone(row["next_attempt_at"])
            self.assertEqual(len(self.log_lines()), baseline_log_count + 1, "重试只补未送达渠道，本地日志不得重复")
            self.assertEqual(len(received), 1)
            self.assertEqual((received[0]["channel"], received[0]["payload"]), ("webhook", payload))
            self.assertEqual(dispatch_notifications(good), {"delivered": 0, "failed": 0})
            self.assertEqual(len(received), 1)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_wecom_channel_delivers_text_message_and_verifies_errcode(self) -> None:
        received: list[dict] = []

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                received.append(json.loads(self.rfile.read(length)))
                body = json.dumps({"errcode": 0, "errmsg": "ok"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            payload = {
                "event": "qc_alert", "alert_id": "QA-wecom-ok", "batch_id": "QB-1", "event_id": "event1",
                "obs_time": "2026-12-01T00:00:00+08:00", "station_code": "QH-AREA", "column_name": "雨量",
                "rule_code": "missing_value", "severity": "P1", "message": "雨量缺测", "detected_at": now_utc(),
            }
            with closing(connect(self.settings.app_db_path)) as conn:
                conn.execute(
                    """INSERT INTO notifications(notification_id,event_type,entity_type,entity_id,payload_json,created_at,status)
                       VALUES('ntf_wecom_ok','qc_alert','qc_alert','QA-wecom-ok',?,?,'pending')""",
                    (canonical_json(payload), now_utc()),
                )
                conn.commit()
            settings = replace(self.settings, notification_wecom_webhook_url=f"http://127.0.0.1:{server.server_port}/send", notification_retry_seconds=30.0)
            self.assertEqual(dispatch_notifications(settings), {"delivered": 1, "failed": 0})
            with closing(connect(self.settings.app_db_path)) as conn:
                row = dict(conn.execute("SELECT * FROM notifications WHERE notification_id='ntf_wecom_ok'").fetchone())
            self.assertEqual((row["status"], parse_json(row["delivered_channels_json"])), ("delivered", ["local_log", "wecom"]))
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["msgtype"], "text")
            content = received[0]["text"]["content"]
            self.assertIn("青河洪水预报", content)
            self.assertIn("质控告警", content)
            self.assertIn("P1", content)
            self.assertIn("missing_value", content)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_wecom_errcode_nonzero_is_failure_without_leaking_key(self) -> None:
        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                body = json.dumps({"errcode": 93000, "errmsg": "invalid webhook url"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            payload = {"event": "qc_alert", "alert_id": "QA-wecom-bad", "rule_code": "missing_value", "severity": "P1", "message": "缺测", "detected_at": now_utc()}
            with closing(connect(self.settings.app_db_path)) as conn:
                conn.execute(
                    """INSERT INTO notifications(notification_id,event_type,entity_type,entity_id,payload_json,created_at,status)
                       VALUES('ntf_wecom_bad','qc_alert','qc_alert','QA-wecom-bad',?,?,'pending')""",
                    (canonical_json(payload), now_utc()),
                )
                conn.commit()
            fake_key = "test-webhook-secret-0001"
            settings = replace(self.settings, notification_wecom_webhook_url=f"http://127.0.0.1:{server.server_port}/send?key={fake_key}", notification_retry_seconds=30.0)
            self.assertEqual(dispatch_notifications(settings), {"delivered": 0, "failed": 1})
            with closing(connect(self.settings.app_db_path)) as conn:
                row = dict(conn.execute("SELECT * FROM notifications WHERE notification_id='ntf_wecom_bad'").fetchone())
            self.assertEqual(row["status"], "failed")
            self.assertIn("errcode=93000", row["last_error"])
            self.assertNotIn(fake_key, row["last_error"], "错误摘要不得泄露 webhook 密钥")
            self.assertIsNotNone(row["next_attempt_at"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_format_wecom_message_recognizable(self) -> None:
        qc = format_wecom_message({"event": "qc_alert", "severity": "P1", "event_id": "event1", "station_code": "QH-AREA", "column_name": "雨量", "rule_code": "missing_value", "message": "雨量缺测", "detected_at": "2026-12-01T00:00:00Z"})
        self.assertIn("质控告警", qc)
        self.assertIn("P1", qc)
        self.assertIn("missing_value", qc)
        failed = format_wecom_message({"event": "forecast_failed", "forecast_id": "fc_1234567890abcdef", "scheme_id": "sch_abc", "error_code": "MODEL_JOB_TIMEOUT", "retryable": True, "error_message": "超时"})
        self.assertIn("预报失败", failed)
        self.assertIn("MODEL_JOB_TIMEOUT", failed)
        product = format_wecom_message({"event": "product_issued", "product_id": "prd_1", "forecast_id": "fc_2", "issued_by": "chief", "content_sha256": "a" * 64, "corrected": False})
        self.assertIn("首次签发", product)

    def test_redact_wecom_url_masks_key(self) -> None:
        url = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test-webhook-secret-0001"
        self.assertEqual(redact_wecom_url(url), "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=***")
        self.assertNotIn("test-webhook-secret-0001", redact_wecom_url(url))


if __name__ == "__main__":
    unittest.main()

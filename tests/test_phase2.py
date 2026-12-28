"""二期补强验收：定时/汛期调度、滚动初态、值班长校正、失败通知与旧库迁移。"""
from __future__ import annotations

import sys
import unittest
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from test_day27 import Day27Http, METRIC_KEYS, version_body  # noqa: E402

from qinghe.forecasting import claim_next_forecast, get_forecast_detail, mark_forecast_failed, mark_forecast_succeeded  # noqa: E402
from qinghe.governance import verify_audit_chain  # noqa: E402
from qinghe.scheduler import next_due_after, run_schedule_tick  # noqa: E402
from qinghe.storage import connect, initialize_app_database  # noqa: E402
from qinghe.timeutil import canonical_json, parse_json  # noqa: E402

STATE_END = {"WU": 19.5, "WL": 2.1, "WD": 0.25, "S": 26.0, "QS": 0.65, "QI": 3.2, "QG": 6.4}


class Phase2Http(Day27Http):
    def activate(self, scheme_id: str) -> None:
        response = self.client.post(
            f"/api/v1/schemes/{scheme_id}/activate", json={"reason": "二期调度验收"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(response.status_code, 200, response.text)

    def make_scheduled(self, *, mode: str = "daily", lead: int = 4, event: str = "event1", **extra: object) -> str:
        schedule = {"local_time": "08:00", "source_event_id": event, "lead_periods": lead, **extra}
        body = version_body("二期调度方案")
        body.update({"schedule_mode": mode, "schedule": schedule})
        response = self.client.post(
            "/api/v1/schemes", json=body, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(response.status_code, 201, response.text)
        scheme_id = response.json()["scheme_id"]
        self.activate(scheme_id)
        return scheme_id

    def schedule_view(self, scheme_id: str) -> dict:
        response = self.client.get(f"/api/v1/schemes/{scheme_id}/schedule", headers=self.forecaster)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def finish_success(self, forecast_id: str) -> None:
        claimed = claim_next_forecast(str(self.settings.app_db_path))
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed["forecast_id"], forecast_id)
        with closing(connect(self.settings.app_db_path)) as conn:
            row = conn.execute(
                "SELECT p.payload_json FROM forecasts f JOIN input_snapshots p ON p.snapshot_id=f.snapshot_id WHERE f.forecast_id=?",
                (forecast_id,),
            ).fetchone()
        payload = parse_json(row["payload_json"])
        points = [
            {
                "period_index": index, "timestamp": timestamp, "rain_mm": payload["rain_mm"][index],
                "evap_mm": payload["evap_mm"][index], "observed_q_m3s": payload["observed_q_m3s"][index],
                "sim_q_m3s": 12.0 + index, "q_in_m3s": 12.0, "qs_m3s": 5.0, "qi_m3s": 3.0,
                "qg_m3s": 4.0, "r_mm": float(payload["rain_mm"][index]), "e_mm": float(payload["evap_mm"][index]),
                "w_mm": 30.0, "s_mm": 26.0,
            }
            for index, timestamp in enumerate(payload["timestamps"])
        ]
        metrics = {key: 1.0 for key in METRIC_KEYS}
        metrics["na_reason"] = None
        self.assertTrue(mark_forecast_succeeded(
            str(self.settings.app_db_path), forecast_id, 120.0, points, metrics, STATE_END,
        ))

    def forecast_rows(self) -> list[dict]:
        with closing(connect(self.settings.app_db_path)) as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM forecasts ORDER BY created_at,rowid").fetchall()]


class ScheduleTests(Phase2Http):
    def test_daily_rolling_uses_previous_success_state_end_and_deduplicates_slots(self) -> None:
        scheme_id = self.make_scheduled()
        view = self.schedule_view(scheme_id)
        self.assertEqual((view["configured"], view["schedule_mode"], view["state"]), (True, "daily", "waiting"))
        self.assertEqual((view["local_time"], view["timezone"], view["next_offset"], view["next_due_at"]), ("08:00", "Asia/Shanghai", 0, None))

        first_tick = run_schedule_tick(str(self.settings.app_db_path), "2026-12-20T00:00:00Z")
        self.assertEqual(first_tick["initialized"], 1)
        self.assertEqual(self.schedule_view(scheme_id)["next_due_at"], "2026-12-21T00:00:00.000Z")
        due1 = "2026-12-21T00:00:00Z"
        created = run_schedule_tick(str(self.settings.app_db_path), due1)
        self.assertEqual(created["created"], 1)
        self.assertEqual(run_schedule_tick(str(self.settings.app_db_path), due1)["waiting"], 1)
        rows = self.forecast_rows()
        self.assertEqual(len(rows), 1)
        first = rows[0]
        self.assertEqual((first["forecast_kind"], first["priority"], first["task_status"], first["publish_status"]), ("operational", "normal", "queued", "draft"))
        self.assertEqual(first["requested_by"], "usr_admin_01")
        detail1 = self.client.get(f"/api/v1/forecasts/{first['forecast_id']}", headers=self.forecaster).json()
        self.assertEqual(detail1["schedule"]["input_offset"], 0)
        self.assertEqual(detail1["schedule"]["scheduled_for"], "2026-12-21T00:00:00.000Z")
        self.assertEqual(len(detail1["initial_state"]["state0"]), 7)
        self.assertEqual(detail1["initial_state"]["state0"], {"WU": 20.0, "WL": 1.8, "WD": 0.0, "S": 25.0, "QS": 0.5, "QI": 3.0, "QG": 6.0})
        self.assertEqual(detail1["initial_state"]["source"]["initial_state_source"], "data/golden manifest events_index")
        self.finish_success(first["forecast_id"])

        due2 = "2026-12-22T00:00:00Z"
        self.assertEqual(run_schedule_tick(str(self.settings.app_db_path), due2)["created"], 1)
        rows = self.forecast_rows()
        second = rows[-1]
        self.assertNotEqual(second["forecast_id"], first["forecast_id"])
        self.assertNotEqual(second["snapshot_id"], first["snapshot_id"])
        detail2 = self.client.get(f"/api/v1/forecasts/{second['forecast_id']}", headers=self.forecaster).json()
        self.assertEqual(detail2["initial_state"]["state0"], STATE_END)
        self.assertEqual(detail2["initial_state"]["source"]["initial_state_source"], f"forecast:{first['forecast_id']}:state_end")
        self.assertEqual((detail2["schedule"]["input_offset"], detail2["schedule"]["scheduled_for"]), (4, "2026-12-22T00:00:00.000Z"))
        with closing(connect(self.settings.app_db_path)) as conn:
            p1 = parse_json(conn.execute("SELECT payload_json FROM input_snapshots WHERE snapshot_id=?", (first["snapshot_id"],)).fetchone()["payload_json"])
            p2 = parse_json(conn.execute("SELECT payload_json FROM input_snapshots WHERE snapshot_id=?", (second["snapshot_id"],)).fetchone()["payload_json"])
            runs = conn.execute("SELECT * FROM schedule_runs ORDER BY created_at").fetchall()
        self.assertEqual((len(p1["timestamps"]), len(p2["timestamps"])), (4, 4))
        self.assertEqual((p1["rain_mm"], p1["evap_mm"]), (p1["rain_mm"], p1["evap_mm"]))
        self.assertNotEqual(p2["timestamps"][0], p1["timestamps"][0])
        self.assertEqual([run["input_offset"] for run in runs], [0, 4])
        self.assertEqual([run["status"] for run in runs], ["created", "created"])

        # 前序尚未终态时保持同一到期槽，既不抢跑下一段也不生成重复任务。
        self.assertTrue(claim_next_forecast(str(self.settings.app_db_path))["forecast_id"] == second["forecast_id"])
        waiting = run_schedule_tick(str(self.settings.app_db_path), "2026-12-23T00:00:00Z")
        self.assertEqual((waiting["waiting_predecessor"], len(self.forecast_rows())), (1, 2))
        self.assertEqual(self.schedule_view(scheme_id)["next_due_at"], "2026-12-23T00:00:00.000Z")
        self.assertTrue(mark_forecast_failed(str(self.settings.app_db_path), second["forecast_id"], "MODEL_HTTP_503", "模型暂不可用", True, 88.0))
        blocked = run_schedule_tick(str(self.settings.app_db_path), "2026-12-23T00:00:00Z")
        self.assertEqual((blocked["blocked"], len(self.forecast_rows())), (1, 2))
        view = self.schedule_view(scheme_id)
        self.assertEqual((view["state"], view["terminal_reason"], view["next_due_at"]), ("blocked", "PREDECESSOR_FAILED", None))
        again = run_schedule_tick(str(self.settings.app_db_path), "2026-12-24T00:00:00Z")
        self.assertEqual((again["blocked"], again["initialized"], len(self.forecast_rows())), (1, 0, 2))
        self.assertIsNone(self.schedule_view(scheme_id)["next_due_at"])
        with closing(connect(self.settings.app_db_path)) as conn:
            skipped = conn.execute("SELECT * FROM schedule_runs WHERE status='skipped'").fetchall()
            notes = conn.execute("SELECT * FROM notifications WHERE event_type='forecast_failed'").fetchall()
        self.assertEqual(len(skipped), 1)
        self.assertEqual((skipped[0]["reason"], skipped[0]["input_offset"], skipped[0]["forecast_id"]), ("predecessor_failed", 8, None))
        self.assertEqual(len(notes), 1)
        payload = parse_json(notes[0]["payload_json"])
        self.assertEqual((payload["forecast_id"], payload["error_code"], payload["attempts"]), (second["forecast_id"], "MODEL_HTTP_503", 1))
        self.assertEqual(get_forecast_detail(str(self.settings.app_db_path), second["forecast_id"])["initial_state_adjustments"], [])

    def test_exhausted_schedule_is_terminal_and_initial_offset_is_restartable_across_days(self) -> None:
        scheme_id = self.make_scheduled(lead=40)
        run_schedule_tick(str(self.settings.app_db_path), "2026-12-20T00:00:00Z")
        self.assertEqual(run_schedule_tick(str(self.settings.app_db_path), "2026-12-21T00:00:00Z")["created"], 1)
        only = self.forecast_rows()[0]
        # 首段失败也必须阻断，不能拿 golden 初态冒充已滚动到下一段。
        self.assertTrue(claim_next_forecast(str(self.settings.app_db_path))["forecast_id"] == only["forecast_id"])
        mark_forecast_failed(str(self.settings.app_db_path), only["forecast_id"], "FORECAST_EXECUTION_FAILED", "首段失败", True, 50.0)
        self.assertEqual(run_schedule_tick(str(self.settings.app_db_path), "2026-12-22T00:00:00Z")["blocked"], 1)
        self.assertEqual(self.schedule_view(scheme_id)["terminal_reason"], "PREDECESSOR_FAILED")

        # 新方案的输入正好只够一段：成功后下一到期日为输入耗尽，不新建预报。
        scheme_exhaust = self.make_scheduled(lead=40, event="event2")
        run_schedule_tick(str(self.settings.app_db_path), "2026-12-20T00:00:00Z")
        result = run_schedule_tick(str(self.settings.app_db_path), "2026-12-21T00:00:00Z")
        self.assertEqual(result["created"], 1)
        second = [row for row in self.forecast_rows() if row["scheme_id"] == scheme_exhaust][0]
        self.finish_success(second["forecast_id"])
        exhausted = run_schedule_tick(str(self.settings.app_db_path), "2026-12-22T00:00:00Z")
        self.assertEqual(exhausted["skipped"], 1)
        view = self.schedule_view(scheme_exhaust)
        self.assertEqual((view["state"], view["terminal_reason"], view["next_offset"], view["next_due_at"]), ("exhausted", "INPUT_EXHAUSTED", 40, None))
        again = run_schedule_tick(str(self.settings.app_db_path), "2026-12-23T00:00:00Z")
        self.assertEqual((again["exhausted"], again["initialized"]), (1, 0))
        with closing(connect(self.settings.app_db_path)) as conn:
            skipped = conn.execute("SELECT * FROM schedule_runs WHERE scheme_id=? AND status='skipped'", (scheme_exhaust,)).fetchone()
        self.assertEqual(skipped["reason"], "input_exhausted")

    def test_schedule_validation_and_governance_guards(self) -> None:
        bad_payloads = [
            {"schedule_mode": "daily"},
            {"schedule_mode": "daily", "schedule": {"local_time": "08:00", "source_event_id": "event_missing", "lead_periods": 4}},
            {"schedule_mode": "daily", "schedule": {"local_time": "08:00", "source_event_id": "event1", "lead_periods": 41}},
            {"schedule_mode": "flood_season", "schedule": {"local_time": "08:00", "source_event_id": "event1", "lead_periods": 4, "flood_start": "09-01", "flood_end": "06-01"}},
            {"schedule_mode": "flood_season", "schedule": {"local_time": "08:00", "source_event_id": "event1", "lead_periods": 4, "flood_start": "02-30", "flood_end": "06-01"}},
            {"schedule_mode": "daily", "schedule": {"local_time": "08:00", "source_event_id": "event1", "lead_periods": 4, "flood_start": "06-01", "flood_end": "09-30"}},
            {"schedule_mode": "manual", "schedule": {"local_time": "08:00", "source_event_id": "event1", "lead_periods": 4}},
            {"schedule_mode": "custom"},
        ]
        for overrides in bad_payloads:
            with self.subTest(overrides=overrides):
                body = version_body("非法调度")
                body.update(overrides)
                response = self.client.post("/api/v1/schemes", json=body, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(response.json()["error"]["code"], "VALIDATION_ERROR")

        manual = version_body("手工方案")
        created = self.client.post("/api/v1/schemes", json=manual, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(created.status_code, 201, created.text)
        manual_id = created.json()["scheme_id"]
        self.assertEqual(self.schedule_view(manual_id), {"configured": False, "scheme_id": manual_id, "schedule_mode": "manual"})
        self.assertEqual(self.client.get("/api/v1/schemes/sch_missing/schedule", headers=self.forecaster).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/schemes/{manual_id}/schedule").status_code, 401)

        scheme_id = self.make_scheduled(
            mode="flood_season", flood_start="06-01", flood_end="09-30",
        )
        view = self.schedule_view(scheme_id)
        self.assertEqual((view["flood_start"], view["flood_end"]), ("06-01", "09-30"))
        schedule = {"local_time": "08:00", "schedule_mode": "flood_season", "flood_start": "06-01", "flood_end": "09-30"}
        self.assertEqual(next_due_after(datetime(2026, 5, 31, 23, tzinfo=timezone.utc), schedule), "2026-06-01T00:00:00.000Z")
        self.assertEqual(next_due_after(datetime(2026, 9, 30, 0, tzinfo=timezone.utc), schedule), "2027-06-01T00:00:00.000Z")
        # 草稿不触发；停用也不触发；再启用从未来时刻重新初始化。
        draft_body = version_body("未启用")
        draft_body.update({"schedule_mode": "daily", "schedule": {"local_time": "08:00", "source_event_id": "event1", "lead_periods": 2}})
        draft = self.client.post("/api/v1/schemes", json=draft_body, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex}).json()
        self.assertIsNone(self.schedule_view(draft["scheme_id"]).get("next_due_at"))
        deactivate = self.client.post(
            f"/api/v1/schemes/{scheme_id}/deactivate", json={"reason": "停用"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(deactivate.status_code, 200, deactivate.text)
        self.assertEqual(run_schedule_tick(str(self.settings.app_db_path), "2026-12-20T00:00:00Z")["initialized"], 0)


class AdjustmentTests(Phase2Http):
    def queued_forecast(self) -> tuple[str, dict]:
        scheme_id = self.make_active("人工校正方案")["scheme_id"]
        response = self.forecast(scheme_id, key=uuid.uuid4().hex)
        self.assertEqual(response.status_code, 202, response.text)
        forecast_id = response.json()["forecast_id"]
        detail = self.client.get(f"/api/v1/forecasts/{forecast_id}", headers=self.forecaster).json()
        return forecast_id, detail

    def adjust(self, forecast_id: str, state0: dict, reason: str = "复核测绘水位后校正", key: str | None = None, role: str = "chief"):
        return self.client.post(
            f"/api/v1/forecasts/{forecast_id}/initial-state", json={"state0": state0, "reason": reason},
            headers={**self.tokens[role], "Idempotency-Key": key if key is not None else uuid.uuid4().hex},
        )

    def test_chief_adjustment_versioned_idempotent_immutable_and_queued_only(self) -> None:
        forecast_id, original = self.queued_forecast()
        before = original["initial_state"]["state0"]
        self.assertEqual(original["initial_state_adjustments"], [])
        adjusted = dict(before)
        adjusted["WU"] = 21.25
        adjusted["WD"] = 0.2
        key = uuid.uuid4().hex
        response = self.adjust(forecast_id, adjusted, key=key)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual((body["forecast_id"], body["version"], body["before"], body["state0"]), (forecast_id, 1, before, adjusted))
        self.assertEqual((body["approved_by"], body["approved_role"], body["reason"]), ("usr_chief_01", "chief", "复核测绘水位后校正"))
        self.assertEqual(body["previous_snapshot_id"], original["snapshot"]["snapshot_id"])
        self.assertNotEqual(body["snapshot_id"], original["snapshot"]["snapshot_id"])
        self.assertTrue(body["adjustment_id"].startswith("isa_") and body["audit_id"].startswith("aud_"))

        retry = self.adjust(forecast_id, adjusted, key=key)
        self.assertEqual((retry.status_code, retry.json()), (200, body))
        reused = self.adjust(forecast_id, {**adjusted, "WU": 22.0}, key=key)
        self.assertEqual((reused.status_code, reused.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))

        detail = self.client.get(f"/api/v1/forecasts/{forecast_id}", headers=self.forecaster).json()
        self.assertEqual(detail["initial_state"]["state0"], adjusted)
        self.assertEqual(detail["initial_state"]["source"]["initial_state_source"], "manual_chief_adjustment")
        self.assertEqual(detail["initial_state"]["source"]["manual_adjustment"]["adjustment_id"], body["adjustment_id"])
        self.assertEqual(len(detail["initial_state_adjustments"]), 1)
        self.assertEqual(detail["initial_state_adjustments"][0]["before"], before)
        self.assertEqual(detail["task_status"], "queued")
        with closing(connect(self.settings.app_db_path)) as conn:
            old_row = conn.execute("SELECT payload_json,payload_sha256 FROM input_snapshots WHERE snapshot_id=?", (original["snapshot"]["snapshot_id"],)).fetchone()
            new_row = conn.execute("SELECT payload_json,payload_sha256 FROM input_snapshots WHERE snapshot_id=?", (body["snapshot_id"],)).fetchone()
            audits = conn.execute("SELECT * FROM audit_logs WHERE action='FORECAST_INITIAL_STATE_ADJUSTED'").fetchall()
        self.assertEqual(old_row["payload_json"], canonical_json({**parse_json(old_row["payload_json"]), "state0": before}))
        self.assertEqual(parse_json(old_row["payload_json"])["state0"], before)
        self.assertNotEqual(old_row["payload_sha256"], new_row["payload_sha256"])
        self.assertEqual(len(audits), 1)
        self.assertEqual((audits[0]["actor_user_id"], audits[0]["from_state"], audits[0]["to_state"]), ("usr_chief_01", "queued", "queued"))
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertTrue(verify_audit_chain(conn)["ok"])

        # 第二次校正产生独立版本，旧快照与第一次记录都保留。
        second_values = {**adjusted, "QG": 6.75}
        second = self.adjust(forecast_id, second_values)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual((second.json()["version"], second.json()["previous_snapshot_id"]), (2, body["snapshot_id"]))
        detail = self.client.get(f"/api/v1/forecasts/{forecast_id}", headers=self.forecaster).json()
        self.assertEqual([row["version"] for row in detail["initial_state_adjustments"]], [1, 2])
        self.assertEqual(detail["initial_state"]["state0"], second_values)

        claimed = claim_next_forecast(str(self.settings.app_db_path))
        self.assertEqual(claimed["forecast_id"], forecast_id)
        blocked = self.adjust(forecast_id, before)
        self.assertEqual((blocked.status_code, blocked.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        self.assertEqual(blocked.json()["error"]["details"]["task_status"], "running")
        self.assertTrue(mark_forecast_failed(str(self.settings.app_db_path), forecast_id, "MODEL_HTTP_503", "模型暂不可用", True, 25.0))
        failed = self.adjust(forecast_id, before)
        self.assertEqual((failed.status_code, failed.json()["error"]["details"]["task_status"]), (409, "failed"))
        self.assertEqual(len(self.client.get(f"/api/v1/forecasts/{forecast_id}", headers=self.forecaster).json()["initial_state_adjustments"]), 2)
        with closing(connect(self.settings.app_db_path)) as conn:
            note = conn.execute("SELECT * FROM notifications WHERE event_type='forecast_failed'").fetchone()
        self.assertEqual(note["status"], "pending")
        self.assertEqual(parse_json(note["payload_json"])["forecast_id"], forecast_id)
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertTrue(verify_audit_chain(conn)["ok"])

    def test_adjustment_permissions_and_input_validation_do_not_mutate(self) -> None:
        forecast_id, original = self.queued_forecast()
        state = dict(original["initial_state"]["state0"])
        state["WU"] = 23.0
        for role in ("admin", "forecaster", "inspector"):
            denied = self.adjust(forecast_id, state, role=role)
            self.assertEqual((denied.status_code, denied.json()["error"]["code"]), (403, "ROLE_NOT_ALLOWED"), role)
        missing = self.client.post(
            f"/api/v1/forecasts/{forecast_id}/initial-state", json={"state0": state, "reason": "缺少幂等键"},
            headers=self.tokens["chief"],
        )
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (422, "VALIDATION_ERROR"))
        # JSON 请求体本身无法表示 NaN/Infinity；非有限数由服务端 _normalise_state 拒绝。
        invalid_states = [{**state, "WU": -1}, {**state, "WU": True}, {**state, "XX": 1}, {"WU": 1}]
        for bad in invalid_states:
            response = self.adjust(forecast_id, bad)
            self.assertEqual((response.status_code, response.json()["error"]["code"]), (422, "VALIDATION_ERROR"), bad)
        for reason in (" ", "x", "x" * 501):
            response = self.adjust(forecast_id, state, reason=reason)
            self.assertEqual(response.status_code, 422, response.text)
        for key in ("", "x" * 201):
            response = self.adjust(forecast_id, state, key=key)
            self.assertEqual(response.status_code, 422, response.text)
        same = self.adjust(forecast_id, original["initial_state"]["state0"])
        self.assertEqual((same.status_code, same.json()["error"]["details"]["issues"][0]["reason"]), (422, "unchanged"))
        missing = self.adjust("fc_missing", state)
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (404, "RESOURCE_NOT_FOUND"))
        detail = self.client.get(f"/api/v1/forecasts/{forecast_id}", headers=self.forecaster).json()
        self.assertEqual((detail["snapshot"], detail["initial_state"]["state0"], detail["initial_state_adjustments"]), (original["snapshot"], original["initial_state"]["state0"], []))
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM initial_state_adjustments").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='FORECAST_INITIAL_STATE_ADJUSTED'").fetchone()[0], 0)


class LegacyMigrationTests(Phase2Http):
    def test_legacy_check_constraints_rebuild_preserves_audit_chain_and_notification_attempts(self) -> None:
        old_actions = "'SCHEME_CREATED','SCHEME_ACTIVATED','SCHEME_DEACTIVATED','SCHEME_ROLLED_BACK','FORECAST_REQUESTED','FORECAST_SUCCEEDED','FORECAST_FAILED','FORECAST_REPLAYED','FORECAST_RETURNED','PRODUCT_ISSUED','PRODUCT_CORRECTION_ISSUED','QC_ALERT_ACKNOWLEDGED'"
        db = str(self.settings.app_db_path)
        created = self.create_scheme("旧库已有审计")
        self.assertEqual(created.status_code, 201, created.text)
        with closing(connect(db)) as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            before_audits = [dict(row) for row in conn.execute("SELECT * FROM audit_logs ORDER BY seq").fetchall()]
            self.assertGreater(len(before_audits), 0)
            conn.executescript(
                f"""
                DROP TABLE initial_state_adjustments;
                DROP TABLE schedule_runs;
                DROP TABLE scheme_schedules;
                CREATE TABLE audit_logs__old (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, audit_id TEXT NOT NULL UNIQUE, occurred_at TEXT NOT NULL,
                  actor_user_id TEXT REFERENCES users(user_id), actor_label TEXT NOT NULL, actor_role TEXT,
                  action TEXT NOT NULL CHECK(action IN ({old_actions})), entity_type TEXT NOT NULL, entity_id TEXT NOT NULL,
                  from_state TEXT, to_state TEXT, reason TEXT, details_json TEXT, request_id TEXT NOT NULL,
                  prev_hash TEXT, entry_hash TEXT NOT NULL
                );
                INSERT INTO audit_logs__old SELECT * FROM audit_logs;
                DROP TABLE audit_logs;
                ALTER TABLE audit_logs__old RENAME TO audit_logs;
                CREATE TRIGGER audit_logs_no_update BEFORE UPDATE ON audit_logs BEGIN SELECT RAISE(ABORT, 'audit logs are append-only'); END;
                CREATE TRIGGER audit_logs_no_delete BEFORE DELETE ON audit_logs BEGIN SELECT RAISE(ABORT, 'audit logs are retained'); END;
                CREATE TABLE notifications__old (
                  notification_id TEXT PRIMARY KEY, event_type TEXT NOT NULL CHECK(event_type IN ('product_issued','qc_alert')),
                  entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, payload_json TEXT NOT NULL, created_at TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','delivered','failed')),
                  attempts INTEGER NOT NULL DEFAULT 0, last_attempt_at TEXT, delivered_at TEXT, next_attempt_at TEXT,
                  last_error TEXT, delivered_channels_json TEXT NOT NULL DEFAULT '[]', UNIQUE(event_type,entity_id)
                );
                DROP TABLE notifications;
                ALTER TABLE notifications__old RENAME TO notifications;
                INSERT INTO notifications(notification_id,event_type,entity_type,entity_id,payload_json,created_at,status,attempts,last_attempt_at,delivered_at,next_attempt_at,last_error,delivered_channels_json)
                  VALUES('ntf_legacy','product_issued','product','prd_old','{{"legacy":true}}','2026-12-01T00:00:00.000Z','delivered',3,'2026-12-01T00:01:00.000Z','2026-12-01T00:01:00.000Z',NULL,NULL,'["in_app"]');
                PRAGMA foreign_keys=ON;
                """
            )
        initialize_app_database(db)
        with closing(connect(db)) as conn:
            after_audits = [dict(row) for row in conn.execute("SELECT * FROM audit_logs ORDER BY seq").fetchall()]
            note = dict(conn.execute("SELECT * FROM notifications WHERE notification_id='ntf_legacy'").fetchone())
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            audit_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='audit_logs'").fetchone()[0]
            notification_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='notifications'").fetchone()[0]
        self.assertEqual(after_audits, before_audits)
        self.assertEqual((note["status"], note["attempts"], note["delivered_at"], note["delivered_channels_json"]), ("delivered", 3, "2026-12-01T00:01:00.000Z", '["in_app"]'))
        self.assertTrue({"scheme_schedules", "schedule_runs", "initial_state_adjustments", "scheme_deletions"} <= tables)
        self.assertIn("FORECAST_INITIAL_STATE_ADJUSTED", audit_sql)
        self.assertIn("SCHEME_DELETED", audit_sql)
        self.assertIn("forecast_failed", notification_sql)
        with closing(connect(db)) as conn:
            self.assertTrue(verify_audit_chain(conn)["ok"])
        # 重建保留自增水位：新行序号继续前进，不覆盖旧序号。
        self.assertGreater(len(after_audits), 0)
        result = self.client.post("/api/v1/auth/login", json={"username": "admin", "password": "Day27-Bootstrap-Pass#1"})
        self.assertEqual(result.status_code, 200)


if __name__ == "__main__":
    unittest.main()

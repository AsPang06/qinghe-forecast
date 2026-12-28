"""课件必做 M4 补全：方案删除墓碑、权限、引用保护与审计链。"""
from __future__ import annotations

import sqlite3
import sys
import unittest
import uuid
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from test_phase2 import Phase2Http  # noqa: E402

from qinghe.governance import verify_audit_chain  # noqa: E402
from qinghe.storage import connect  # noqa: E402


class SchemeDeletionTests(Phase2Http):
    def delete(self, scheme_id: str, *, role: str = "admin", reason: str = "登记错误且未投入使用", key: str | None = None):
        headers = dict(self.tokens[role])
        if key is not None:
            headers["Idempotency-Key"] = key
        return self.client.request(
            "DELETE", f"/api/v1/schemes/{scheme_id}", json={"reason": reason}, headers=headers,
        )

    def test_draft_delete_is_tombstone_idempotent_and_audited(self) -> None:
        created = self.create_scheme("误登记方案")
        self.assertEqual(created.status_code, 201, created.text)
        scheme_id = created.json()["scheme_id"]
        key = uuid.uuid4().hex
        first = self.delete(scheme_id, key=key)
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertEqual((body["action"], body["previous_active_scheme_id"]), ("SCHEME_DELETED", None))
        self.assertEqual((body["scheme"]["scheme_id"], body["scheme"]["name"], body["scheme"]["status"]), (scheme_id, "误登记方案", "draft"))
        self.assertTrue(body["audit_id"].startswith("aud_"))

        # 同键同载荷返回首次结果，不追加第二条删除审计或墓碑。
        replay = self.delete(scheme_id, key=key)
        self.assertEqual((replay.status_code, replay.json()), (200, body))
        reused = self.delete(scheme_id, key=key, reason="同一幂等键的不同载荷")
        self.assertEqual((reused.status_code, reused.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))

        # 删除后从全部读路径隐藏：列表、详情、调度视图及新预报方案列表。
        self.assertEqual(self.client.get("/api/v1/schemes", headers=self.forecaster).json()["items"], [])
        self.assertEqual(self.client.get(f"/api/v1/schemes/{scheme_id}", headers=self.forecaster).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/schemes/{scheme_id}/schedule", headers=self.forecaster).status_code, 404)
        self.assertEqual(self.delete(scheme_id, key=uuid.uuid4().hex).status_code, 404)
        with closing(connect(self.settings.app_db_path)) as conn:
            scheme = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (scheme_id,)).fetchone()
            revisions = conn.execute("SELECT COUNT(*) FROM scheme_revisions WHERE scheme_id=?", (scheme_id,)).fetchone()[0]
            tombstone = dict(conn.execute("SELECT * FROM scheme_deletions WHERE scheme_id=?", (scheme_id,)).fetchone())
            audits = conn.execute("SELECT * FROM audit_logs WHERE action='SCHEME_DELETED'").fetchall()
            self.assertEqual((scheme["name"], scheme["status"], revisions), ("误登记方案", "draft", 1))
            self.assertEqual((tombstone["deleted_by"], tombstone["reason"]), ("usr_admin_01", "登记错误且未投入使用"))
            self.assertEqual(len(audits), 1)
            self.assertEqual((audits[0]["audit_id"], audits[0]["to_state"], audits[0]["actor_role"]), (body["audit_id"], "deleted", "admin"))
            self.assertTrue(verify_audit_chain(conn)["ok"])
            # 墓碑及原修订记录均不可被篡改或清除，保留的是历史而不是可重用的删除标记。
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE scheme_deletions SET reason='篡改' WHERE scheme_id=?", (scheme_id,))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM scheme_deletions WHERE scheme_id=?", (scheme_id,))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE scheme_revisions SET recorded_at=recorded_at WHERE scheme_id=?", (scheme_id,))
            self.assertTrue(verify_audit_chain(conn)["ok"])

    def test_delete_permissions_and_validation_never_mutate(self) -> None:
        created = self.create_scheme("权限校验草稿")
        scheme_id = created.json()["scheme_id"]
        for role in ("forecaster", "chief", "inspector"):
            denied = self.delete(scheme_id, role=role, key=uuid.uuid4().hex)
            self.assertEqual((denied.status_code, denied.json()["error"]["code"]), (403, "ROLE_NOT_ALLOWED"), role)
        missing = self.delete(scheme_id)
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (422, "VALIDATION_ERROR"))
        for reason in (" ", "x", "x" * 501):
            invalid = self.delete(scheme_id, reason=reason, key=uuid.uuid4().hex)
            self.assertEqual((invalid.status_code, invalid.json()["error"]["code"]), (422, "VALIDATION_ERROR"), reason)
        self.assertEqual(self.delete("sch_missing", key=uuid.uuid4().hex).status_code, 404)
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM scheme_deletions").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='SCHEME_DELETED'").fetchone()[0], 0)
            self.assertTrue(verify_audit_chain(conn)["ok"])

    def test_delete_refuses_active_and_schemes_with_forecast_or_schedule_runs(self) -> None:
        active_id = self.make_active("活动方案不可删除")["scheme_id"]
        active_attempt = self.delete(active_id, key=uuid.uuid4().hex)
        self.assertEqual((active_attempt.status_code, active_attempt.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        self.assertEqual(active_attempt.json()["error"]["details"], {"current_status": "active"})
        deactivate = self.client.post(
            f"/api/v1/schemes/{active_id}/deactivate", json={"reason": "停用后拟清理"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(deactivate.status_code, 200, deactivate.text)
        # 从未产生预报或调度结果的已停用方案可删除；当前没有 active 方案。
        self.assertEqual(self.delete(active_id, key=uuid.uuid4().hex).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/schemes", headers=self.admin).json()["items"], [])

        used_id = self.make_active("已有预报的方案")["scheme_id"]
        forecast = self.forecast(used_id, key=uuid.uuid4().hex)
        self.assertEqual(forecast.status_code, 202, forecast.text)
        forecast_id = forecast.json()["forecast_id"]
        deactivate_used = self.client.post(
            f"/api/v1/schemes/{used_id}/deactivate", json={"reason": "保留历史"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(deactivate_used.status_code, 200, deactivate_used.text)
        used_attempt = self.delete(used_id, key=uuid.uuid4().hex)
        self.assertEqual((used_attempt.status_code, used_attempt.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        self.assertEqual(used_attempt.json()["error"]["details"], {"forecasts": 1, "schedule_runs": 0})
        detail = self.client.get(f"/api/v1/forecasts/{forecast_id}", headers=self.forecaster)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["scheme_id"], used_id)
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM scheme_deletions WHERE scheme_id=?", (used_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM schemes WHERE scheme_id=?", (used_id,)).fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action='SCHEME_DELETED'").fetchone()[0], 1)
            self.assertTrue(verify_audit_chain(conn)["ok"])


if __name__ == "__main__":
    unittest.main()

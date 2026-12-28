"""核心业务贯通阶段验收：方案治理、预报异步流水线、结果/CSV、回放、审计链。

全部使用标准库 unittest；成功链路启动**真实**的独立模型服务子进程并走 HTTP。
使用工作区内显式创建的目录（本环境的 tempfile 目录会被沙箱拒绝写入）。
"""
from __future__ import annotations

import csv
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from qinghe.api import create_app  # noqa: E402
from qinghe.forecasting import recover_interrupted_forecasts  # noqa: E402
from qinghe.governance import Actor, transition_scheme, verify_audit_chain  # noqa: E402
from qinghe.settings import Settings  # noqa: E402
from qinghe.storage import connect  # noqa: E402

PASSWORD = "Day27-Bootstrap-Pass#1"
TOKEN = "day27-internal-token-only-for-tests"
TEST_TMP = ROOT / "_probe" / "testtmp"
SCHEME_FIELDS = {
    "scheme_id", "basin_id", "name", "model_name", "model_version", "param_set_name", "param_set_version",
    "schedule_mode", "status", "revision", "created_by", "created_at", "first_activated_at", "deactivated_at",
}
PREDICTION_FIELDS = {
    "sim_q_m3s", "q_in_m3s", "qs_m3s", "qi_m3s", "qg_m3s", "r_mm", "e_mm", "w_mm", "s_mm",
}
METRIC_KEYS = {
    "dc", "rmse", "kge", "peak_obs_m3s", "peak_sim_m3s", "peak_err_pct", "peak_time_err_h",
    "runoff_depth_obs_mm", "runoff_depth_sim_mm", "runoff_depth_err_pct",
}


def workdir(tag: str) -> Path:
    path = TEST_TMP / f"{tag}-{uuid.uuid4().hex[:10]}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def make_settings(tmp: Path, *, model_url: str = "http://127.0.0.1:9", worker: bool = False) -> Settings:
    return Settings(
        app_db_path=tmp / "app.sqlite3", model_jobs_db_path=tmp / "model.sqlite3",
        model_url=model_url, internal_token=TOKEN, session_ttl_minutes=30,
        bootstrap_password=PASSWORD, password_iterations=1000, model_request_timeout_seconds=0.8,
        forecast_worker_enabled=worker, forecast_poll_interval_seconds=0.02,
        forecast_job_timeout_seconds=6.0, forecast_idle_wait_seconds=0.03,
    )


def version_body(name: str = "青河一期率定方案") -> dict:
    return {
        "name": name, "basin_id": "qinghe", "model_name": "xaj", "model_version": "1.0.0",
        "param_set_name": "calib-2023A", "param_set_version": "1.0.0", "schedule_mode": "manual",
    }


class Day27Http(unittest.TestCase):
    """每个测试独立应用数据库；成功模型链路由子类启动真实模型服务。"""

    model_url = "http://127.0.0.1:9"
    worker = False

    def setUp(self) -> None:
        self.tmp = workdir(type(self).__name__)
        self.settings = make_settings(self.tmp, model_url=self.model_url, worker=self.worker)
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.tokens: dict[str, dict[str, str]] = {}
        for role in ("admin", "forecaster", "chief", "inspector"):
            response = self.client.post("/api/v1/auth/login", json={"username": role, "password": PASSWORD})
            self.assertEqual(response.status_code, 200, response.text)
            self.tokens[role] = {"Authorization": "Bearer " + response.json()["access_token"]}
        self.admin = self.tokens["admin"]
        self.forecaster = self.tokens["forecaster"]

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def create_scheme(self, scheme_name: str = "青河一期率定方案", key: str | None = None, **overrides):
        body = version_body(scheme_name)
        body.update(overrides)
        return self.client.post(
            "/api/v1/schemes", json=body, headers={**self.admin, "Idempotency-Key": key or uuid.uuid4().hex}
        )

    def make_active(self, name: str = "青河一期率定方案") -> dict:
        created = self.create_scheme(name)
        self.assertEqual(created.status_code, 201, created.text)
        scheme_id = created.json()["scheme_id"]
        activated = self.client.post(
            f"/api/v1/schemes/{scheme_id}/activate", json={"reason": "初始启用"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        return activated.json()["scheme"]

    def forecast(self, scheme_id: str, *, kind: str = "historical_replay", selection: dict | None = None,
                 key: str | None = None, role: str = "forecaster", priority: str | None = None):
        body = {"scheme_id": scheme_id, "forecast_kind": kind, "input": selection or {"event_id": "event1"}}
        if priority is not None:
            body["priority"] = priority
        headers = dict(self.tokens[role]) if role in self.tokens else {}
        if key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post("/api/v1/forecasts", json=body, headers=headers)

    def wait_forecast(self, forecast_id: str, *, timeout: float = 12.0) -> dict:
        deadline = time.monotonic() + timeout
        last: dict | None = None
        while time.monotonic() < deadline:
            response = self.client.get(f"/api/v1/forecasts/{forecast_id}", headers=self.forecaster)
            self.assertEqual(response.status_code, 200, response.text)
            last = response.json()
            if last["task_status"] in ("succeeded", "failed"):
                return last
            time.sleep(0.02)
        self.fail(f"预报任务未在 {timeout}s 内结束: {last}")


class SchemeGovernanceTests(Day27Http):
    def test_creation_is_draft_only_admin_and_idempotent(self) -> None:
        key = uuid.uuid4().hex
        created = self.create_scheme(key=key)
        self.assertEqual(created.status_code, 201, created.text)
        body = created.json()
        self.assertEqual(set(body), SCHEME_FIELDS)
        self.assertTrue(body["scheme_id"].startswith("sch_"))
        self.assertEqual((body["status"], body["revision"], body["created_by"]), ("draft", 1, "usr_admin_01"))
        self.assertIsNone(body["first_activated_at"])
        self.assertIsNone(body["deactivated_at"])
        self.assertEqual(created.headers["Location"], f"/api/v1/schemes/{body['scheme_id']}")

        # 新建只登记草稿，没有任何自动生效副作用。
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM schemes WHERE status='active'").fetchone()["n"], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM schemes").fetchone()["n"], 1)

        # 管理员以外角色被拒；未认证被拒。
        for role in ("forecaster", "chief", "inspector"):
            denied = self.client.post("/api/v1/schemes", json=version_body("越权创建"), headers={**self.tokens[role], "Idempotency-Key": uuid.uuid4().hex})
            self.assertEqual(denied.status_code, 403, denied.text)
            self.assertEqual(denied.json()["error"]["code"], "ROLE_NOT_ALLOWED")
        self.assertEqual(self.client.post("/api/v1/schemes", json=version_body("匿名创建")).status_code, 401)
        # 所有角色可读草稿；不存在 404。
        for role in ("admin", "forecaster", "chief", "inspector"):
            listed = self.client.get("/api/v1/schemes", headers=self.tokens[role])
            self.assertEqual(listed.status_code, 200, listed.text)
            self.assertEqual(listed.json()["total"], 1)
            got = self.client.get(f"/api/v1/schemes/{body['scheme_id']}", headers=self.tokens[role])
            self.assertEqual(got.status_code, 200)
            self.assertEqual(got.json(), body)
        missing = self.client.get("/api/v1/schemes/sch_missing", headers=self.admin)
        self.assertEqual((missing.status_code, missing.json()["error"]["code"]), (404, "RESOURCE_NOT_FOUND"))

        # 相同操作者+幂等键+同载荷：返回完全相同的首次响应，不新增方案或审计。
        again = self.client.post("/api/v1/schemes", json=version_body(), headers={**self.admin, "Idempotency-Key": key})
        self.assertEqual(again.status_code, 201)
        self.assertEqual(again.json(), body)
        changed = self.create_scheme("另一个名字", key=key)
        self.assertEqual((changed.status_code, changed.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))
        no_key = self.client.post("/api/v1/schemes", json=version_body("缺键"), headers=self.admin)
        self.assertEqual(no_key.status_code, 422)
        issue = no_key.json()["error"]["details"]["issues"][0]
        self.assertEqual((issue["field"], issue["reason"]), ("Idempotency-Key", "missing"))
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM schemes").fetchone()["n"], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM audit_logs WHERE action='SCHEME_CREATED'").fetchone()["n"], 1)

        # 语义校验：仅支持 manual/青河/已登记且哈希一致的参数集。
        for field, value, reason in (
            ("schedule_mode", "daily", "required_for_scheduled_mode"),
            ("basin_id", "other", "unsupported_basin"),
            ("name", "   ", "blank"),
            ("param_set_version", "9.9.9", "unknown_param_set_version"),
            ("model_version", "9.9.9", "unknown_model_version"),
        ):
            rejected = self.create_scheme("非法配置", **{field: value})
            self.assertEqual(rejected.status_code, 422, (field, rejected.text))
            self.assertEqual(rejected.json()["error"]["details"]["issues"][0]["reason"], reason, field)
        extra = self.create_scheme("多余字段", parameters={"K": 1})
        self.assertEqual(extra.status_code, 422)
        self.assertEqual(extra.json()["error"]["code"], "VALIDATION_ERROR")

    def test_lifecycle_single_active_displacement_rollback_and_revision_history(self) -> None:
        first = self.create_scheme("方案A")
        self.assertEqual(first.status_code, 201)
        sid_a = first.json()["scheme_id"]
        # 非法动作：非管理员、无效原因、重复作用同一状态。
        denied = self.client.post(f"/api/v1/schemes/{sid_a}/activate", json={"reason": "越权启用"}, headers={**self.forecaster, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual((denied.status_code, denied.json()["error"]["code"]), (403, "ROLE_NOT_ALLOWED"))
        for reason in (" x ", "x"):
            invalid = self.client.post(f"/api/v1/schemes/{sid_a}/activate", json={"reason": reason}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
            self.assertEqual(invalid.status_code, 422, invalid.text)
        for action in ("rollback", "deactivate"):
            bad = self.client.post(f"/api/v1/schemes/{sid_a}/{action}", json={"reason": "尚未生效"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
            self.assertEqual((bad.status_code, bad.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        missing = self.client.post("/api/v1/schemes/sch_missing/activate", json={"reason": "不存在"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(missing.status_code, 404)

        key_a = uuid.uuid4().hex
        act_a = self.client.post(f"/api/v1/schemes/{sid_a}/activate", json={"reason": " 首次启用 "}, headers={**self.admin, "Idempotency-Key": key_a})
        self.assertEqual(act_a.status_code, 200, act_a.text)
        body_a = act_a.json()
        self.assertEqual(set(body_a), {"action", "scheme", "previous_active_scheme_id", "audit_id", "request_id"})
        self.assertEqual(body_a["action"], "SCHEME_ACTIVATED")
        self.assertEqual((body_a["scheme"]["status"], body_a["scheme"]["revision"]), ("active", 2))
        self.assertIsNone(body_a["previous_active_scheme_id"])
        first_activated = body_a["scheme"]["first_activated_at"]
        self.assertIsNotNone(first_activated)
        self.assertIsNone(body_a["scheme"]["deactivated_at"])
        self.assertTrue(body_a["audit_id"].startswith("aud_"))
        self.assertEqual(act_a.headers["Location"], f"/api/v1/schemes/{sid_a}")
        # 幂等重放返回原响应（即使当前状态已变化也先查幂等记录）；同键不同载荷冲突。
        self.assertEqual(self.client.post(f"/api/v1/schemes/{sid_a}/activate", json={"reason": " 首次启用 "}, headers={**self.admin, "Idempotency-Key": key_a}).json(), body_a)
        reused = self.client.post(f"/api/v1/schemes/{sid_a}/activate", json={"reason": "不同原因"}, headers={**self.admin, "Idempotency-Key": key_a})
        self.assertEqual((reused.status_code, reused.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))
        repeat = self.client.post(f"/api/v1/schemes/{sid_a}/activate", json={"reason": "再次启用"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual((repeat.status_code, repeat.json()["error"]["code"]), (409, "STATE_CONFLICT"))

        sid_b = self.create_scheme("方案B").json()["scheme_id"]
        act_b = self.client.post(f"/api/v1/schemes/{sid_b}/activate", json={"reason": "切换方案B"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(act_b.status_code, 200, act_b.text)
        self.assertEqual(act_b.json()["action"], "SCHEME_ACTIVATED")
        self.assertEqual(act_b.json()["previous_active_scheme_id"], sid_a)
        self.assertEqual((act_b.json()["scheme"]["status"], act_b.json()["scheme"]["revision"]), ("active", 2))
        a_after = self.client.get(f"/api/v1/schemes/{sid_a}", headers=self.admin).json()
        self.assertEqual((a_after["status"], a_after["revision"]), ("inactive", 3))
        self.assertIsNotNone(a_after["deactivated_at"])
        self.assertEqual(a_after["first_activated_at"], first_activated)
        with closing(connect(self.settings.app_db_path)) as conn:
            rows = conn.execute("SELECT status,COUNT(*) AS n FROM schemes GROUP BY status ORDER BY status").fetchall()
            self.assertEqual([(r["status"], r["n"]) for r in rows], [("active", 1), ("inactive", 1)])

        # 回滚：将曾生效的 A 再次激活，B 被置换；首次生效时间保持历史值。
        rb = self.client.post(f"/api/v1/schemes/{sid_a}/rollback", json={"reason": "回到已稳定版本"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(rb.json()["action"], "SCHEME_ROLLED_BACK")
        self.assertEqual(rb.json()["previous_active_scheme_id"], sid_b)
        self.assertEqual((rb.json()["scheme"]["status"], rb.json()["scheme"]["revision"]), ("active", 4))
        self.assertEqual(rb.json()["scheme"]["first_activated_at"], first_activated)
        self.assertIsNone(rb.json()["scheme"]["deactivated_at"])
        b_after = self.client.get(f"/api/v1/schemes/{sid_b}", headers=self.admin).json()
        self.assertEqual((b_after["status"], b_after["revision"]), ("inactive", 3))
        # 从未生效的草稿不能“回滚”。
        sid_c = self.create_scheme("方案C草稿").json()["scheme_id"]
        never = self.client.post(f"/api/v1/schemes/{sid_c}/rollback", json={"reason": "尝试回滚草稿"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual((never.status_code, never.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        # 停用：无 active 是合法状态；再次停用冲突；之后可回滚恢复。
        stop = self.client.post(f"/api/v1/schemes/{sid_a}/deactivate", json={"reason": "维护停用"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(stop.status_code, 200, stop.text)
        self.assertEqual((stop.json()["action"], stop.json()["scheme"]["status"], stop.json()["scheme"]["revision"]), ("SCHEME_DEACTIVATED", "inactive", 5))
        self.assertIsNotNone(stop.json()["scheme"]["deactivated_at"])
        again = self.client.post(f"/api/v1/schemes/{sid_a}/deactivate", json={"reason": "重复停用"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(again.status_code, 409)
        revived = self.client.post(f"/api/v1/schemes/{sid_a}/rollback", json={"reason": "维护后恢复"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(revived.status_code, 200, revived.text)
        self.assertEqual((revived.json()["scheme"]["status"], revived.json()["scheme"]["revision"]), ("active", 6))
        self.assertEqual(revived.json()["scheme"]["first_activated_at"], first_activated)

        with closing(connect(self.settings.app_db_path)) as conn:
            active = conn.execute("SELECT scheme_id FROM schemes WHERE status='active'").fetchall()
            self.assertEqual([r["scheme_id"] for r in active], [sid_a])
            revs = conn.execute("SELECT revision,status,source_action FROM scheme_revisions WHERE scheme_id=? ORDER BY revision", (sid_a,)).fetchall()
            self.assertEqual([(r["revision"], r["status"], r["source_action"]) for r in revs], [
                (1, "draft", "SCHEME_CREATED"), (2, "active", "SCHEME_ACTIVATED"),
                (3, "inactive", "SCHEME_DISPLACED_BY_ACTIVATION"), (4, "active", "SCHEME_ROLLED_BACK"),
                (5, "inactive", "SCHEME_DEACTIVATED"), (6, "active", "SCHEME_ROLLED_BACK"),
            ])
            # 审计正文只记录原因/修订/置换关系；参数值绝不能出现在方案视图或审计详情里。
            audits = conn.execute("SELECT * FROM audit_logs WHERE entity_type='scheme' AND entity_id=? ORDER BY seq", (sid_a,)).fetchall()
            self.assertEqual([a["action"] for a in audits], [
                "SCHEME_CREATED", "SCHEME_ACTIVATED", "SCHEME_ROLLED_BACK", "SCHEME_DEACTIVATED", "SCHEME_ROLLED_BACK",
            ])
            # 被置换只改变 A 的状态与修订（不冒充 A 自己发起的动作）；置换事实记录在 B 的激活审计中。
            b_audit = conn.execute(
                "SELECT * FROM audit_logs WHERE entity_id=? AND action='SCHEME_ACTIVATED'", (sid_b,)
            ).fetchone()
            self.assertEqual(json.loads(b_audit["details_json"])["displaced_scheme_id"], sid_a)
            self.assertEqual(json.loads(b_audit["details_json"])["displaced_revision_before"], 2)
            self.assertEqual(json.loads(b_audit["details_json"])["displaced_revision_after"], 3)
            for audit in audits:
                self.assertNotIn("K_", audit["details_json"] or "")
                self.assertNotIn("parameters", audit["details_json"] or "")
            rollback_row = next(a for a in audits if a["action"] == "SCHEME_ROLLED_BACK")
            self.assertEqual(rollback_row["reason"], "回到已稳定版本")
            self.assertTrue(audits[-1]["prev_hash"])
            chain = verify_audit_chain(conn)
            self.assertTrue(chain["ok"], chain)
            self.assertEqual(chain["entries"], conn.execute("SELECT COUNT(*) AS n FROM audit_logs").fetchone()["n"])
            self.assertEqual(chain["head_hash"], conn.execute("SELECT entry_hash FROM audit_logs ORDER BY seq DESC LIMIT 1").fetchone()["entry_hash"])

    def test_concurrent_activation_keeps_single_active_invariant(self) -> None:
        ids = [self.create_scheme(f"并发方案{i}").json()["scheme_id"] for i in range(2)]
        actor = Actor("usr_admin_01", "admin", "admin")

        def activate(index: int):
            return transition_scheme(
                str(self.settings.app_db_path), actor, ids[index], "activate", f"并发启用{index}",
                "concurrent-" + uuid.uuid4().hex, f"req_concurrency_{index}",
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(activate, [0, 1]))
        self.assertEqual([result[0] for result in results], [200, 200])
        with closing(connect(self.settings.app_db_path)) as conn:
            active_rows = conn.execute("SELECT scheme_id FROM schemes WHERE status='active'").fetchall()
            self.assertEqual(len(active_rows), 1)
            self.assertIn(active_rows[0]["scheme_id"], ids)
            rows = conn.execute("SELECT scheme_id,status,revision FROM schemes WHERE scheme_id IN (?,?) ORDER BY scheme_id", tuple(ids)).fetchall()
            self.assertEqual(sorted((r["status"], r["revision"]) for r in rows), [("active", 2), ("inactive", 3)])
            self.assertTrue(verify_audit_chain(conn)["ok"])

    def test_audit_query_is_admin_only_filterable_and_hash_chained(self) -> None:
        scheme = self.make_active("审计测试方案")
        sid = scheme["scheme_id"]
        self.client.post(f"/api/v1/schemes/{sid}/deactivate", json={"reason": "审计过滤测试"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.client.post(f"/api/v1/schemes/{sid}/rollback", json={"reason": "恢复用于审计"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        for role in ("forecaster", "chief", "inspector"):
            denied = self.client.get("/api/v1/audit-logs", headers=self.tokens[role])
            self.assertEqual((denied.status_code, denied.json()["error"]["code"]), (403, "ROLE_NOT_ALLOWED"))
        self.assertEqual(self.client.get("/api/v1/audit-logs").status_code, 401)

        response = self.client.get(f"/api/v1/audit-logs?entity_type=scheme&entity_id={sid}&limit=100", headers=self.admin)
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(set(payload), {"items", "total", "limit", "offset"})
        self.assertEqual(payload["total"], 4)
        self.assertEqual(payload["limit"], 100)
        self.assertEqual([item["action"] for item in payload["items"]], ["SCHEME_ROLLED_BACK", "SCHEME_DEACTIVATED", "SCHEME_ACTIVATED", "SCHEME_CREATED"])
        for item in payload["items"]:
            self.assertEqual(item["actor_user_id"], "usr_admin_01")
            self.assertEqual(item["actor_role"], "admin")
            self.assertEqual(item["actor_label"], "admin")
            self.assertTrue(item["request_id"].startswith("req_"))
            self.assertRegex(item["occurred_at"], r"^\d{4}-\d\d-\d\dT.*Z$")
            # 链：当前条 prev_hash 等于下一条（更旧）的 entry_hash。
            self.assertEqual(len(item["entry_hash"]), 64)
        for newer, older in zip(payload["items"], payload["items"][1:]):
            self.assertEqual(newer["prev_hash"], older["entry_hash"])
        self.assertEqual(payload["items"][-1]["prev_hash"], None)
        self.assertEqual(payload["items"][0]["reason"], "恢复用于审计")
        self.assertEqual(payload["items"][0]["details"]["previous_active_scheme_id"], None)
        self.assertEqual(payload["items"][0]["details"]["revision_before"], 3)
        self.assertEqual(payload["items"][0]["details"]["revision_after"], 4)
        self.assertEqual(payload["items"][0]["from_state"], "inactive")
        self.assertEqual(payload["items"][0]["to_state"], "active")

        rolled = self.client.get("/api/v1/audit-logs?action=SCHEME_ROLLED_BACK", headers=self.admin).json()
        self.assertEqual(rolled["total"], 1)
        self.assertEqual(rolled["items"][0]["entity_id"], sid)
        by_actor = self.client.get("/api/v1/audit-logs?actor_user_id=usr_admin_01&limit=2", headers=self.admin).json()
        self.assertEqual((by_actor["total"], len(by_actor["items"]), by_actor["limit"]), (4, 2, 2))
        paged = self.client.get("/api/v1/audit-logs?limit=2&offset=2", headers=self.admin).json()
        self.assertEqual([i["action"] for i in paged["items"]], ["SCHEME_ACTIVATED", "SCHEME_CREATED"])
        none = self.client.get("/api/v1/audit-logs?occurred_from=2099-01-01T00:00:00Z", headers=self.admin).json()
        self.assertEqual((none["total"], none["items"]), (0, []))
        future = self.client.get("/api/v1/audit-logs?occurred_to=2099-01-01T00:00:00%2B08:00", headers=self.admin).json()
        self.assertEqual(future["total"], 4)
        for bad in ("occurred_from=yesterday", "action=DROP_TABLE", "limit=0"):
            self.assertEqual(self.client.get(f"/api/v1/audit-logs?{bad}", headers=self.admin).status_code, 422, bad)
        with closing(connect(self.settings.app_db_path)) as conn:
            chain = verify_audit_chain(conn)
            self.assertTrue(chain["ok"], chain)
            self.assertEqual(chain["entries"], 4)
            # 只增触发器：更新/删除被数据库拒绝。
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE audit_logs SET reason='篡改' WHERE entity_id=?", (sid,))
            conn.rollback()
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM audit_logs WHERE entity_id=?", (sid,))
            conn.rollback()
            self.assertTrue(verify_audit_chain(conn)["ok"])


class ModelBackedHttp(Day27Http):
    """类级启动真实模型服务子进程，测试经 HTTP 调用，不用 mock 替代数值内核。"""

    worker = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.service_dir = workdir("ModelService")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        cls.port = sock.getsockname()[1]
        sock.close()
        cls.model_url = f"http://127.0.0.1:{cls.port}"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        env["QINGHE_MODEL_DB_PATH"] = str(cls.service_dir / "model.sqlite3")
        env["QINGHE_INTERNAL_TOKEN"] = TOKEN
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "qinghe.model_service:create_app", "--factory",
             "--host", "127.0.0.1", "--port", str(cls.port), "--log-level", "warning"],
            cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        deadline = time.monotonic() + 15.0
        last_error: str = ""
        while time.monotonic() < deadline:
            if cls.proc.poll() is not None:
                raise RuntimeError("模型服务子进程提前退出: " + (cls.proc.stderr.read() if cls.proc.stderr else ""))
            try:
                response = httpx.get(cls.model_url + "/health", headers={"X-Internal-Token": TOKEN}, timeout=0.3)
                if response.status_code == 200:
                    break
                last_error = f"{response.status_code} {response.text[:120]}"
            except httpx.HTTPError as exc:
                last_error = str(exc)
            time.sleep(0.05)
        else:
            cls.proc.terminate()
            raise RuntimeError("模型服务未在 15s 内就绪: " + last_error)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.wait(timeout=5)
        if cls.proc.stderr is not None:
            cls.proc.stderr.close()
        shutil.rmtree(cls.service_dir, ignore_errors=True)


class ForecastSuccessTests(ModelBackedHttp):
    def test_historical_forecast_result_csv_query_idempotency_and_replay(self) -> None:
        scheme = self.make_active()
        sid = scheme["scheme_id"]
        key = uuid.uuid4().hex
        accepted = self.forecast(sid, key=key)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        submitted = accepted.json()
        fid = submitted["forecast_id"]
        self.assertTrue(fid.startswith("fc_"))
        self.assertEqual(accepted.headers["Location"], f"/api/v1/forecasts/{fid}")
        self.assertEqual((submitted["task_status"], submitted["publish_status"], submitted["forecast_kind"]), ("queued", "draft", "historical_replay"))
        self.assertEqual((submitted["scheme_id"], submitted["scheme_revision"], submitted["requested_by"]), (sid, 2, "usr_forecaster_01"))
        self.assertEqual((submitted["attempt_count"], submitted["duration_ms"], submitted["error"], submitted["replay_of_forecast_id"]), (1, None, None, None))
        self.assertTrue(submitted["audit_id"].startswith("aud_"))
        self.assertTrue(submitted["request_id"].startswith("req_"))
        self.assertEqual(accepted.headers.get("X-Request-ID"), submitted["request_id"])

        detail = self.wait_forecast(fid)
        self.assertEqual(detail["task_status"], "succeeded", detail)
        self.assertIsNone(detail["error"])
        self.assertIsNotNone(detail["started_at"])
        self.assertIsNotNone(detail["finished_at"])
        self.assertGreaterEqual(detail["duration_ms"], 0.0)
        self.assertEqual(len(detail["points"]), 40)
        self.assertEqual([p["period_index"] for p in detail["points"]], list(range(40)))
        self.assertEqual(detail["points"][0]["timestamp"], "2023-06-22T00:00:00+08:00")
        self.assertTrue(all(set(p) == PREDICTION_FIELDS | {"period_index", "timestamp", "rain_mm", "evap_mm", "observed_q_m3s"} for p in detail["points"]))
        self.assertEqual(detail["points"][0]["observed_q_m3s"], 8.6)
        self.assertAlmostEqual(detail["points"][0]["sim_q_m3s"], 7.697508, places=6)
        self.assertAlmostEqual(detail["points"][0]["evap_mm"], 0.797)
        self.assertEqual(detail["points"][0]["rain_mm"], 0.0)
        for point in detail["points"]:
            for name in PREDICTION_FIELDS:
                self.assertGreaterEqual(point[name], 0.0, name)
            self.assertGreaterEqual(point["observed_q_m3s"], 0.0)
        self.assertEqual(set(detail["metrics"]), METRIC_KEYS | {"na_reason"})
        # 质量收口阶段水量平衡修复（透水面积产流记入蓄水变化）后 event1 的数值：
        # DC 由 0.999738048391094 微降至 0.9997330895237562，RMSE 由 1.215296448 变为 1.226745585。
        self.assertAlmostEqual(detail["metrics"]["dc"], 0.9997330895237562, places=10)
        self.assertAlmostEqual(detail["metrics"]["rmse"], 1.2267455847491076, places=9)
        self.assertIsNone(detail["metrics"]["na_reason"])
        self.assertEqual(set(detail["state_end"]), {"WU", "WL", "WD", "S", "QS", "QI", "QG"})
        self.assertAlmostEqual(detail["state_end"]["QG"], 3.4380290131133022, places=9)
        # 冻结版本与快照可追溯，且不泄露参数真值。
        self.assertEqual(detail["versions"]["model_name"], "xaj")
        self.assertEqual(detail["versions"]["model_version"], "1.0.0")
        self.assertEqual(detail["versions"]["param_set_name"], "calib-2023A")
        self.assertEqual(detail["versions"]["param_set_version"], "1.0.0")
        self.assertEqual(len(detail["versions"]["yaml_sha256"]), 64)
        self.assertTrue(detail["snapshot"]["snapshot_id"].startswith("snap_"))
        self.assertEqual(detail["snapshot"]["event_id"], "event1")
        self.assertEqual(len(detail["snapshot"]["payload_sha256"]), 64)
        self.assertNotIn("parameters", detail)

        # CSV：BOM + UTF-8，逐字段与详情一致；导出只读成功任务。
        exported = self.client.get(f"/api/v1/forecasts/{fid}/export?format=csv", headers=self.admin)
        self.assertEqual(exported.status_code, 200, exported.text[:200])
        self.assertTrue(exported.headers["content-type"].startswith("text/csv"))
        self.assertIn(f'filename="forecast-{fid}.csv"', exported.headers["content-disposition"])
        self.assertEqual(exported.headers["x-content-type-options"], "nosniff")
        self.assertTrue(exported.content.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 40)
        self.assertEqual(list(rows[0]), ["period_index", "timestamp", "rain_mm", "evap_mm", "observed_q_m3s", "sim_q_m3s", "q_in_m3s", "qs_m3s", "qi_m3s", "qg_m3s", "r_mm", "e_mm", "w_mm", "s_mm"])
        for row, point in zip(rows, detail["points"]):
            for name in ("period_index",):
                self.assertEqual(int(row[name]), point[name])
            self.assertEqual(float(row["sim_q_m3s"]), point["sim_q_m3s"])
            self.assertEqual(float(row["observed_q_m3s"]), point["observed_q_m3s"])
            self.assertEqual(float(row["qg_m3s"]), point["qg_m3s"])
            self.assertEqual(row["timestamp"], point["timestamp"])
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid}/export?format=json", headers=self.admin).status_code, 422)

        # 查询过滤、分页、RBAC；所有角色可读预报与导出。
        for role in ("admin", "forecaster", "chief", "inspector"):
            self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid}", headers=self.tokens[role]).status_code, 200)
            self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid}/export", headers=self.tokens[role]).status_code, 200)
            self.assertEqual(self.client.get("/api/v1/forecasts", headers=self.tokens[role]).status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/forecasts/{fid}", headers={}).status_code, 401)
        filtered = self.client.get(f"/api/v1/forecasts?task_status=succeeded&publish_status=draft&scheme_id={sid}&limit=5", headers=self.admin).json()
        self.assertEqual((filtered["total"], filtered["limit"], filtered["offset"], [i["forecast_id"] for i in filtered["items"]]), (1, 5, 0, [fid]))
        self.assertEqual(self.client.get("/api/v1/forecasts?task_status=failed", headers=self.admin).json()["total"], 0)
        self.assertEqual(self.client.get("/api/v1/forecasts?limit=101", headers=self.admin).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/forecasts?task_status=unknown", headers=self.admin).status_code, 422)
        self.assertEqual(self.client.get("/api/v1/forecasts/fc_missing", headers=self.admin).json()["error"]["code"], "RESOURCE_NOT_FOUND")

        # 受理幂等：同键同载荷返回首次原响应；同键异载荷 409；换键新任务。
        replayed_accept = self.forecast(sid, key=key)
        self.assertEqual(replayed_accept.status_code, 202)
        self.assertEqual(replayed_accept.json(), submitted)
        conflict = self.forecast(sid, kind="operational", selection={"start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00"}, key=key)
        self.assertEqual((conflict.status_code, conflict.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))
        urgent = self.forecast(sid, key=uuid.uuid4().hex, priority="urgent")
        self.assertEqual(urgent.status_code, 202, urgent.text)
        self.assertNotEqual(urgent.json()["forecast_id"], fid)
        self.assertEqual(urgent.json()["priority"], "urgent")
        self.assertEqual(self.wait_forecast(urgent.json()["forecast_id"])["task_status"], "succeeded")
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecasts").fetchone()["n"], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM audit_logs WHERE action='FORECAST_REQUESTED'").fetchone()["n"], 2)
            self.assertTrue(verify_audit_chain(conn)["ok"])

        requested_audit = self.client.get(f"/api/v1/audit-logs?entity_type=forecast&entity_id={fid}", headers=self.admin)
        self.assertEqual(requested_audit.status_code, 200, requested_audit.text)
        audit = requested_audit.json()
        self.assertEqual(audit["total"], 2)
        self.assertEqual([i["action"] for i in audit["items"]], ["FORECAST_SUCCEEDED", "FORECAST_REQUESTED"])
        self.assertEqual((audit["items"][1]["actor_user_id"], audit["items"][1]["from_state"], audit["items"][1]["to_state"]), ("usr_forecaster_01", None, "queued"))
        self.assertEqual(audit["items"][1]["details"]["scheme_id"], sid)
        self.assertEqual(audit["items"][1]["details"]["scheme_revision"], 2)
        self.assertEqual(audit["items"][1]["details"]["snapshot_id"], detail["snapshot"]["snapshot_id"])
        self.assertEqual((audit["items"][0]["actor_user_id"], audit["items"][0]["actor_label"], audit["items"][0]["actor_role"]), (None, "系统执行器", "system"))
        self.assertEqual((audit["items"][0]["from_state"], audit["items"][0]["to_state"]), ("running", "succeeded"))
        self.assertEqual(audit["items"][0]["details"]["n_points"], 40)
        self.assertEqual(audit["items"][0]["request_id"], submitted["request_id"])

        # 回放：新任务、不改写原任务/原结果；同键幂等；重算结果逐项一致。
        original_snapshot = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.forecaster).json()
        replay_key = uuid.uuid4().hex
        replay = self.client.post(f"/api/v1/forecasts/{fid}/replay", headers={**self.forecaster, "Idempotency-Key": replay_key})
        self.assertEqual(replay.status_code, 202, replay.text)
        replay_body = replay.json()
        rid = replay_body["forecast_id"]
        self.assertNotEqual(rid, fid)
        self.assertEqual((replay_body["replay_of_forecast_id"], replay_body["task_status"], replay_body["publish_status"]), (fid, "queued", "draft"))
        self.assertEqual((replay_body["scheme_id"], replay_body["scheme_revision"], replay_body["requested_by"]), (sid, 2, "usr_forecaster_01"))
        self.assertEqual(replay.headers["Location"], f"/api/v1/forecasts/{rid}")
        replay_same = self.client.post(f"/api/v1/forecasts/{fid}/replay", headers={**self.forecaster, "Idempotency-Key": replay_key})
        self.assertEqual(replay_same.status_code, 202)
        self.assertEqual(replay_same.json(), replay_body)
        replay_detail = self.wait_forecast(rid)
        self.assertEqual(replay_detail["task_status"], "succeeded", replay_detail)
        self.assertEqual(replay_detail["replay_of_forecast_id"], fid)
        self.assertEqual(replay_detail["forecast_kind"], "historical_replay")
        self.assertEqual(replay_detail["points"], original_snapshot["points"])
        self.assertEqual(replay_detail["metrics"], original_snapshot["metrics"])
        self.assertEqual(replay_detail["state_end"], original_snapshot["state_end"])
        self.assertEqual(replay_detail["versions"], original_snapshot["versions"])
        self.assertEqual(replay_detail["snapshot"]["snapshot_id"], original_snapshot["snapshot"]["snapshot_id"])
        self.assertEqual(replay_detail["snapshot"]["payload_sha256"], original_snapshot["snapshot"]["payload_sha256"])
        original_after = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.forecaster).json()
        self.assertEqual(original_after, original_snapshot)
        replay_audit = self.client.get(f"/api/v1/audit-logs?entity_type=forecast&entity_id={rid}", headers=self.admin).json()
        self.assertEqual([i["action"] for i in replay_audit["items"]], ["FORECAST_SUCCEEDED", "FORECAST_REPLAYED"])
        self.assertEqual(replay_audit["items"][1]["details"]["replay_of_forecast_id"], fid)
        self.assertEqual(replay_audit["items"][1]["details"]["snapshot_id"], original_snapshot["snapshot"]["snapshot_id"])
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecasts WHERE forecast_id=?", (fid,)).fetchone()["n"], 1)
            self.assertTrue(verify_audit_chain(conn)["ok"])
        # 权限与不存在资源。
        for role in ("admin", "chief", "inspector"):
            denied = self.client.post(f"/api/v1/forecasts/{fid}/replay", headers={**self.tokens[role], "Idempotency-Key": uuid.uuid4().hex})
            self.assertEqual((denied.status_code, denied.json()["error"]["code"]), (403, "ROLE_NOT_ALLOWED"))
        denied = self.forecast(sid, role="admin", key=uuid.uuid4().hex)
        self.assertEqual(denied.status_code, 403)
        missing_replay = self.client.post("/api/v1/forecasts/fc_missing/replay", headers={**self.forecaster, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(missing_replay.status_code, 404)

    def test_operational_window_prefix_and_full_event_length(self) -> None:
        scheme = self.make_active("运行态窗口方案")
        sid = scheme["scheme_id"]
        prefix = self.forecast(sid, kind="operational", key=uuid.uuid4().hex, selection={
            "start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00",
        })
        self.assertEqual(prefix.status_code, 202, prefix.text)
        self.assertEqual(prefix.json()["forecast_kind"], "operational")
        detail = self.wait_forecast(prefix.json()["forecast_id"])
        self.assertEqual(detail["task_status"], "succeeded", detail)
        # end_at 是包含在内的最后时点：00:00 与 06:00 共 2 个 6h 观测点。
        self.assertEqual(len(detail["points"]), 2, "窗口时段计数必须是首尾闭合的观测点数")
        self.assertEqual([p["timestamp"] for p in detail["points"]], ["2023-06-22T00:00:00+08:00", "2023-06-22T06:00:00+08:00"])
        self.assertEqual([p["period_index"] for p in detail["points"]], [0, 1])
        self.assertTrue(all(p["observed_q_m3s"] is None for p in detail["points"]))
        self.assertEqual(detail["points"][0]["rain_mm"], 0.0)
        self.assertEqual(detail["points"][0]["evap_mm"], 0.797)
        self.assertTrue(all(value is None for key, value in detail["metrics"].items() if key != "na_reason"))
        self.assertIn("运行态预报不纳入实测对比", detail["metrics"]["na_reason"])
        self.assertEqual(set(detail["state_end"]), {"WU", "WL", "WD", "S", "QS", "QI", "QG"})
        exported = self.client.get(f"/api/v1/forecasts/{detail['forecast_id']}/export", headers=self.forecaster)
        self.assertEqual(exported.status_code, 200)
        rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["observed_q_m3s"] == "" for row in rows))
        self.assertEqual(float(rows[0]["sim_q_m3s"]), detail["points"][0]["sim_q_m3s"])

        # 传入 UTC 的等价表示（带 Z）应解析到同一事件；整场 end_at 覆盖 40 个时点而不是 39 个。
        full = self.forecast(sid, kind="operational", key=uuid.uuid4().hex, selection={
            "start_at": "2023-06-21T16:00:00Z", "end_at": "2023-07-01T10:00:00Z",
        })
        self.assertEqual(full.status_code, 202, full.text)
        full_detail = self.wait_forecast(full.json()["forecast_id"])
        self.assertEqual(full_detail["task_status"], "succeeded", full_detail)
        self.assertEqual(len(full_detail["points"]), 40)
        self.assertEqual(full_detail["points"][-1]["timestamp"], "2023-07-01T18:00:00+08:00")
        # 整场窗口的输入与 event1 历史回放相同：模拟过程线前两点应完全一致。
        self.assertEqual(full_detail["points"][:2], detail["points"])

        # 非法/不可用选择：在受理阶段拒绝并留下明确的契约错误码。
        invalid_cases = [
            ({"scheme_id": sid, "forecast_kind": "historical_replay", "input": {"start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00"}}, 422, "historical_replay_requires_event"),
            ({"scheme_id": sid, "forecast_kind": "operational", "input": {"event_id": "event1"}}, 422, "operational_requires_window"),
            ({"scheme_id": sid, "forecast_kind": "operational", "input": {"start_at": "2023-06-22T00:00:00", "end_at": "2023-06-22T06:00:00+08:00"}}, 422, "invalid_datetime"),
            ({"scheme_id": sid, "forecast_kind": "operational", "input": {"start_at": "2023-06-22T06:00:00+08:00", "end_at": "2023-06-22T00:00:00+08:00"}}, 422, "must_be_after_start_at"),
            ({"scheme_id": sid, "forecast_kind": "operational", "input": {"start_at": "2023-06-22T01:00:00+08:00", "end_at": "2023-06-22T07:00:00+08:00"}}, 409, "window_unavailable"),
            ({"scheme_id": sid, "forecast_kind": "operational", "input": {"start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T07:00:00+08:00"}}, 409, "window_unavailable"),
            ({"scheme_id": sid, "forecast_kind": "operational", "input": {"start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-07-02T00:00:00+08:00"}}, 409, "window_unavailable"),
            ({"scheme_id": sid, "forecast_kind": "historical_replay", "input": {"event_id": "event-not-found"}}, 409, "event_unavailable"),
        ]
        for payload, expected_status, marker in invalid_cases:
            bad = self.client.post("/api/v1/forecasts", json=payload, headers={**self.forecaster, "Idempotency-Key": uuid.uuid4().hex})
            self.assertEqual(bad.status_code, expected_status, (payload, bad.text))
            self.assertIn(marker, bad.text)
            self.assertIn(bad.json()["error"]["code"], ("VALIDATION_ERROR", "STATE_CONFLICT"))
            self.assertTrue(bad.json()["error"]["request_id"].startswith("req_"))
            self.assertEqual(bad.headers["X-Request-ID"], bad.json()["error"]["request_id"])
        missing_key = self.forecast(sid, kind="operational", selection={"start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00"})
        self.assertEqual(missing_key.status_code, 422)
        self.assertIn("Idempotency-Key", missing_key.text)
        short_key = self.forecast(sid, kind="operational", key="short", selection={"start_at": "2023-06-22T00:00:00+08:00", "end_at": "2023-06-22T06:00:00+08:00"})
        self.assertEqual((short_key.status_code, short_key.json()["error"]["code"]), (422, "VALIDATION_ERROR"))
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecasts").fetchone()["n"], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM input_snapshots").fetchone()["n"], 2)
            self.assertTrue(verify_audit_chain(conn)["ok"])

    def test_only_active_scheme_can_forecast_and_snapshot_is_frozen(self) -> None:
        draft = self.create_scheme("未生效草稿").json()
        blocked = self.forecast(draft["scheme_id"], key=uuid.uuid4().hex)
        self.assertEqual((blocked.status_code, blocked.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        self.assertEqual(blocked.json()["error"]["details"]["current_status"], "draft")
        missing = self.forecast("sch_missing", key=uuid.uuid4().hex)
        self.assertEqual(missing.status_code, 404)
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecasts").fetchone()["n"], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM input_snapshots").fetchone()["n"], 0)

        active = self.make_active("已生效方案")
        sid = active["scheme_id"]
        accepted = self.forecast(sid, key=uuid.uuid4().hex).json()
        fid = accepted["forecast_id"]
        detail = self.wait_forecast(fid)
        self.assertEqual(detail["task_status"], "succeeded")
        # 生效后切换/停用方案不改变已受理任务的冻结修订、版本、快照；它仍可成功查询与回放。
        second = self.make_active("新生效方案")
        self.assertEqual(second["status"], "active")
        stopped = self.client.post(f"/api/v1/schemes/{second['scheme_id']}/deactivate", json={"reason": "测试无生效方案"}, headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(stopped.status_code, 200)
        after = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.forecaster).json()
        self.assertEqual(after, detail)
        self.assertEqual(after["scheme_revision"], 2)
        # 没有 active 方案时不能发起新的预报。
        none_active = self.forecast(sid, key=uuid.uuid4().hex)
        self.assertEqual((none_active.status_code, none_active.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        # 既有冻结快照仍可被预报员回放。
        replay = self.client.post(f"/api/v1/forecasts/{fid}/replay", headers={**self.forecaster, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(replay.status_code, 202, replay.text)
        self.assertEqual(self.wait_forecast(replay.json()["forecast_id"])["task_status"], "succeeded")


class ForecastFailureTests(Day27Http):
    """模型服务不可达时：任务失败、无半截结果、审计留痕且可解释。"""

    worker = True
    model_url = "http://127.0.0.1:9"

    def test_unavailable_model_fails_cleanly_without_partial_results(self) -> None:
        scheme = self.make_active("失效模型链路方案")
        sid = scheme["scheme_id"]
        accepted = self.forecast(sid, key=uuid.uuid4().hex)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        fid = accepted.json()["forecast_id"]
        detail = self.wait_forecast(fid, timeout=8.0)
        self.assertEqual(detail["task_status"], "failed", detail)
        self.assertEqual(detail["error"], {"code": "MODEL_SERVICE_UNAVAILABLE", "message": "模型服务不可用或请求超时，请稍后重试", "retryable": True})
        self.assertNotIn("127.0.0.1", detail["error"]["message"])
        self.assertNotIn("points", detail)
        self.assertNotIn("metrics", detail)
        self.assertNotIn("state_end", detail)
        self.assertEqual(len(detail["versions"]["yaml_sha256"]), 64)
        self.assertEqual(detail["publish_status"], "draft")
        self.assertEqual(self.client.get("/api/v1/forecasts?task_status=failed", headers=self.admin).json()["total"], 1)
        export = self.client.get(f"/api/v1/forecasts/{fid}/export", headers=self.forecaster)
        self.assertEqual((export.status_code, export.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        audit = self.client.get(f"/api/v1/audit-logs?entity_type=forecast&entity_id={fid}", headers=self.admin).json()
        self.assertEqual([i["action"] for i in audit["items"]], ["FORECAST_FAILED", "FORECAST_REQUESTED"])
        failed = audit["items"][0]
        self.assertEqual((failed["actor_role"], failed["from_state"], failed["to_state"], failed["reason"]), ("system", "running", "failed", "MODEL_SERVICE_UNAVAILABLE"))
        self.assertEqual((failed["details"]["error_code"], failed["details"]["retryable"]), ("MODEL_SERVICE_UNAVAILABLE", True))
        with closing(connect(self.settings.app_db_path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecast_points WHERE forecast_id=?", (fid,)).fetchone()["n"], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS n FROM forecast_metrics WHERE forecast_id=?", (fid,)).fetchone()["n"], 0)
            stored = conn.execute("SELECT state_end_json,error_code,finished_at FROM forecasts WHERE forecast_id=?", (fid,)).fetchone()
            self.assertEqual((stored["state_end_json"], stored["error_code"]), (None, "MODEL_SERVICE_UNAVAILABLE"))
            self.assertIsNotNone(stored["finished_at"])
            self.assertTrue(verify_audit_chain(conn)["ok"])

        # 失败任务也保有冻结快照，可原样重放；同样得到干净失败，不影响原记录。
        replay = self.client.post(f"/api/v1/forecasts/{fid}/replay", headers={**self.forecaster, "Idempotency-Key": uuid.uuid4().hex})
        self.assertEqual(replay.status_code, 202, replay.text)
        rid = replay.json()["forecast_id"]
        self.assertEqual(replay.json()["replay_of_forecast_id"], fid)
        again = self.wait_forecast(rid, timeout=8.0)
        self.assertEqual((again["task_status"], again["error"]["code"]), ("failed", "MODEL_SERVICE_UNAVAILABLE"))
        original_after = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.forecaster).json()
        self.assertEqual(original_after, detail)

    def test_interrupted_running_task_recovers_as_failed(self) -> None:
        scheme = self.make_active("中断恢复方案")
        # 停止后台线程，构造“进程在执行中退出”的持久化现场。
        self.app.state.forecast_worker.stop()
        accepted = self.forecast(scheme["scheme_id"], key=uuid.uuid4().hex)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        fid = accepted.json()["forecast_id"]
        with closing(connect(self.settings.app_db_path)) as conn:
            conn.execute("UPDATE forecasts SET task_status='running', started_at='2026-12-26T00:00:00.000Z' WHERE forecast_id=?", (fid,))
            conn.commit()
        # 启动恢复：不能静默成功，也不能删除/伪装原尝试。
        recovered = recover_interrupted_forecasts(str(self.settings.app_db_path))
        self.assertEqual(recovered, 1)
        detail = self.client.get(f"/api/v1/forecasts/{fid}", headers=self.forecaster).json()
        self.assertEqual(detail["task_status"], "failed")
        self.assertEqual(detail["error"]["code"], "WORKER_INTERRUPTED")
        self.assertTrue(detail["error"]["retryable"])
        self.assertEqual(detail["attempt_count"], 1)
        self.assertNotIn("points", detail)
        audit = self.client.get(f"/api/v1/audit-logs?entity_type=forecast&entity_id={fid}", headers=self.admin).json()
        self.assertEqual([i["action"] for i in audit["items"]], ["FORECAST_FAILED", "FORECAST_REQUESTED"])
        self.assertEqual(audit["items"][0]["reason"], "WORKER_INTERRUPTED")
        self.assertEqual(recover_interrupted_forecasts(str(self.settings.app_db_path)), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

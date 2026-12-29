"""R4：参数版本运行期登记、方案灰度发布/晋级/回滚与冻结引用保护。"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
import unittest
import uuid
from contextlib import closing
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from test_phase2 import Phase2Http  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from qinghe.governance import verify_audit_chain  # noqa: E402
from qinghe.model_service import create_app as create_model_app  # noqa: E402
from qinghe.storage import connect  # noqa: E402

BASELINE_YAML = ROOT / "configs" / "params" / "qinghe" / "calib-2023A.yaml"
BASELINE = ("calib-2023A", "1.0.0")
TARGET = ("calib-2024-rollout", "2.0.0")


def param_yaml(name: str, version: str, **overrides: float) -> str:
    doc = yaml.safe_load(BASELINE_YAML.read_text(encoding="utf-8"))
    doc["name"] = name
    doc["version"] = version
    doc["parameters"].update(overrides)
    return yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)


TARGET_YAML = param_yaml(*TARGET, K=0.85, WLM=60.0)


class RolloutApiTests(Phase2Http):
    # ---- helpers ---------------------------------------------------------
    def register(self, *, yaml_text: str = TARGET_YAML, name: str | None = None, version: str | None = None,
                 reason: str = "新增率定版本用于灰度验证", role: str = "admin", key: str | None = "auto"):
        payload = {"yaml_text": yaml_text, "reason": reason}
        headers = dict(self.tokens[role])
        if key == "auto":
            headers["Idempotency-Key"] = uuid.uuid4().hex
        elif key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post("/api/v1/param-sets", json=payload, headers=headers)

    def start(self, scheme_id: str, *, target: tuple[str, str] = TARGET, percent: int = 50,
              role: str = "admin", key: str | None = "auto", reason: str = "开始小流量灰度"):
        payload = {
            "target_model_name": "xaj", "target_model_version": "1.0.0",
            "target_param_set_name": target[0], "target_param_set_version": target[1],
            "canary_percent": percent, "reason": reason,
        }
        headers = dict(self.tokens[role])
        if key == "auto":
            headers["Idempotency-Key"] = uuid.uuid4().hex
        elif key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post(f"/api/v1/schemes/{scheme_id}/rollouts", json=payload, headers=headers)

    def canary(self, rollout_id: str, percent: int, *, role: str = "admin", key: str | None = "auto", reason: str = "调整灰度比例"):
        headers = dict(self.tokens[role])
        if key == "auto":
            headers["Idempotency-Key"] = uuid.uuid4().hex
        elif key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post(
            f"/api/v1/rollouts/{rollout_id}/canary",
            json={"canary_percent": percent, "reason": reason}, headers=headers,
        )

    def promote(self, rollout_id: str, *, role: str = "admin", key: str | None = "auto", reason: str = "灰度达标转全量"):
        headers = dict(self.tokens[role])
        if key == "auto":
            headers["Idempotency-Key"] = uuid.uuid4().hex
        elif key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post(f"/api/v1/rollouts/{rollout_id}/promote", json={"reason": reason}, headers=headers)

    def rollback(self, rollout_id: str, *, role: str = "admin", key: str | None = "auto", reason: str = "立即回滚到基线"):
        headers = dict(self.tokens[role])
        if key == "auto":
            headers["Idempotency-Key"] = uuid.uuid4().hex
        elif key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post(f"/api/v1/rollouts/{rollout_id}/rollback", json={"reason": reason}, headers=headers)

    def active_with_target(self) -> tuple[dict, str]:
        scheme = self.make_active("R4 灰度方案")
        registered = self.register()
        self.assertEqual(registered.status_code, 201, registered.text)
        return scheme, registered.json()["yaml_sha256"]

    # ---- tests -----------------------------------------------------------
    def test_register_parameter_set_admin_idempotent_readonly_and_audited(self) -> None:
        before_health = self.client.get("/health").json()
        self.assertEqual(before_health["checks"]["param_registry"]["status"], "ok")
        key = uuid.uuid4().hex
        first = self.register(key=key)
        self.assertEqual(first.status_code, 201, first.text)
        body = first.json()
        expected_sha = hashlib.sha256(TARGET_YAML.encode("utf-8")).hexdigest()
        self.assertEqual((body["name"], body["version"], body["yaml_sha256"]), (*TARGET, expected_sha))
        self.assertEqual((body["source"], body["registered_by"]), ("runtime", "usr_admin_01"))
        self.assertEqual(body["parameters"]["K"], 0.85)
        self.assertEqual(body["parameters"]["WLM"], 60.0)
        self.assertTrue(body["audit_id"].startswith("aud_"))
        self.assertEqual(first.headers["Location"], f"/api/v1/param-sets/{TARGET[0]}/{TARGET[1]}")

        replay = self.register(key=key)
        self.assertEqual((replay.status_code, replay.json()), (201, body))
        reused = self.register(key=key, reason="同键但不同载荷")
        self.assertEqual((reused.status_code, reused.json()["error"]["code"]), (409, "IDEMPOTENCY_KEY_REUSED"))
        duplicate = self.register()
        self.assertEqual((duplicate.status_code, duplicate.json()["error"]["code"]), (409, "VERSION_CONFLICT"))
        self.assertEqual(duplicate.json()["error"]["details"], {"name": TARGET[0], "version": TARGET[1]})

        # 同名新版本可登记；已登记的版本永久只读。
        later = self.register(yaml_text=param_yaml(TARGET[0], "2.0.1", K=0.86))
        self.assertEqual(later.status_code, 201, later.text)

        for role in ("forecaster", "chief", "inspector"):
            denied = self.register(role=role)
            self.assertEqual((denied.status_code, denied.json()["error"]["code"]), (403, "ROLE_NOT_ALLOWED"), role)
        self.assertEqual(self.register(key=None).status_code, 422)
        for bad_text in ("", "schema_version: 1\nname: broken\nversion: 1.0.0\nparameters: {K: 1}\n",
                         TARGET_YAML.replace("K: 0.85", "K: -1")):
            invalid = self.register(yaml_text=bad_text)
            self.assertEqual((invalid.status_code, invalid.json()["error"]["code"]), (422, "VALIDATION_ERROR"), bad_text[:30])
        self.assertEqual(self.register(yaml_text=param_yaml("bad name", "1.0.0")).status_code, 422)
        self.assertEqual(self.register(yaml_text=param_yaml("valid-name", "v1")).status_code, 422)

        detail = self.client.get(f"/api/v1/param-sets/{TARGET[0]}/{TARGET[1]}", headers=self.admin)
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual((detail.json()["source"], detail.json()["registered_by"]), ("runtime", "usr_admin_01"))
        listed = self.client.get("/api/v1/param-sets", headers=self.admin).json()
        self.assertIn(TARGET, [(item["name"], item["version"]) for item in listed["items"]])
        for role in ("forecaster", "chief", "inspector"):
            self.assertEqual(self.client.get("/api/v1/param-sets", headers=self.tokens[role]).status_code, 403)
        self.assertEqual(self.client.get("/health").json()["checks"]["param_registry"]["status"], "ok")

        with closing(connect(self.settings.app_db_path)) as conn:
            artifact = conn.execute(
                "SELECT * FROM param_set_artifacts WHERE name=? AND version=?", TARGET
            ).fetchone()
            self.assertEqual((artifact["yaml_text"], artifact["yaml_sha256"], artifact["source"]), (TARGET_YAML, expected_sha, "runtime"))
            audits = conn.execute("SELECT * FROM audit_logs WHERE action='PARAM_SET_REGISTERED' ORDER BY rowid").fetchall()
            self.assertEqual(len(audits), 2)
            self.assertEqual((audits[0]["audit_id"], audits[0]["actor_role"], audits[0]["entity_id"]), (body["audit_id"], "admin", "@".join(TARGET)))
            self.assertTrue(verify_audit_chain(conn)["ok"])
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE param_set_artifacts SET yaml_text='tampered' WHERE name=? AND version=?", TARGET)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM param_set_artifacts WHERE name=? AND version=?", TARGET)
            conn.rollback()

    def test_canary_bucketing_promotion_rollback_and_old_forecasts_frozen(self) -> None:
        scheme = self.make_active("R4 路由与回滚方案")
        scheme_id = scheme["scheme_id"]
        target_sha = self.register().json()["yaml_sha256"]
        base_sha = self.client.get(f"/api/v1/param-sets/{BASELINE[0]}/{BASELINE[1]}", headers=self.admin).json()["yaml_sha256"]
        old = self.forecast(scheme_id, key=uuid.uuid4().hex)
        self.assertEqual(old.status_code, 202, old.text)
        old_id = old.json()["forecast_id"]
        self.assertIsNone(self.client.get(f"/api/v1/forecasts/{old_id}", headers=self.forecaster).json()["rollout"])

        # 非管理员不可写；必填幂等键、比例范围与原因校验。
        for role in ("forecaster", "chief", "inspector"):
            self.assertEqual(self.start(scheme_id, role=role).status_code, 403, role)
        self.assertEqual(self.start(scheme_id, key=None).status_code, 422)
        for percent in (0, 100, -1, 101):
            invalid = self.start(scheme_id, percent=percent)
            self.assertEqual((invalid.status_code, invalid.json()["error"]["code"]), (422, "VALIDATION_ERROR"), percent)
        self.assertEqual(self.start(scheme_id, reason=" ").status_code, 422)
        self.assertEqual(self.start(scheme_id, target=("missing-param", "1.0.0")).status_code, 422)

        start_key = uuid.uuid4().hex
        started = self.start(scheme_id, target=("missing-param", "9.9.9"), key=start_key)
        self.assertEqual(started.status_code, 422, started.text)

        # 用已登记目标发起：同键重放、异键冲突、并发第二路冲突。
        registered_ok = self.start(scheme_id, percent=50, key=None)
        self.assertEqual(registered_ok.status_code, 422)  # 缺幂等键被拒绝
        key = uuid.uuid4().hex
        first = self.start(scheme_id, percent=50, key=key)
        self.assertEqual(first.status_code, 201, first.text)
        rollout = first.json()
        rollout_id = rollout["rollout_id"]
        self.assertEqual((rollout["status"], rollout["canary_percent"], rollout["scheme_id"]), ("canary", 50, scheme_id))
        self.assertEqual((rollout["base"]["param_set_name"], rollout["base"]["param_set_version"], rollout["base"]["yaml_sha256"]), (*BASELINE, base_sha))
        self.assertEqual((rollout["target"]["param_set_name"], rollout["target"]["param_set_version"], rollout["target"]["yaml_sha256"]), (*TARGET, target_sha))
        self.assertEqual(self.start(scheme_id, percent=50, key=key).json(), rollout)
        self.assertEqual(self.start(scheme_id, percent=50, key=key, reason="不同原因").status_code, 409)
        second = self.start(scheme_id, percent=60)
        self.assertEqual((second.status_code, second.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        self.assertEqual(second.json()["error"]["details"], {"rollout_id": rollout_id})

        # 调整灰度比例：幂等、审计，旧比例不可伪装成功。
        changed = self.canary(rollout_id, 70, key="canary-key-0001")
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(changed.json()["canary_percent"], 70)
        self.assertEqual(self.canary(rollout_id, 70).status_code, 422)
        for percent in (0, 100):
            self.assertEqual(self.canary(rollout_id, percent).status_code, 422)
        for role in ("forecaster", "chief", "inspector"):
            self.assertEqual(self.canary(rollout_id, 80, role=role).status_code, 403)
        self.assertEqual(self.canary(rollout_id, 80, key=None).status_code, 422)

        # 新预报按 rollout_id:forecast_id 确定性分桶，目标/对照均命中。
        assigned: list[dict] = []
        for _ in range(30):
            response = self.forecast(scheme_id, key=uuid.uuid4().hex)
            self.assertEqual(response.status_code, 202, response.text)
            detail = self.client.get(f"/api/v1/forecasts/{response.json()['forecast_id']}", headers=self.forecaster)
            self.assertEqual(detail.status_code, 200, detail.text)
            assigned.append(detail.json())
        cohorts = {item["rollout"]["cohort"] for item in assigned}
        self.assertEqual(cohorts, {"canary", "control"})
        for detail in assigned:
            assignment = detail["rollout"]
            self.assertEqual(assignment["rollout_id"], rollout_id)
            expected_bucket = int.from_bytes(hashlib.sha256(f"{rollout_id}:{detail['forecast_id']}".encode()).digest()[:4], "big") % 100
            self.assertEqual(assignment["bucket"], expected_bucket)
            if expected_bucket < 70:
                self.assertEqual(assignment["cohort"], "canary")
                self.assertEqual((detail["versions"]["param_set_name"], detail["versions"]["param_set_version"], detail["versions"]["yaml_sha256"]), (*TARGET, target_sha))
            else:
                self.assertEqual(assignment["cohort"], "control")
                self.assertEqual((detail["versions"]["param_set_name"], detail["versions"]["param_set_version"], detail["versions"]["yaml_sha256"]), (*BASELINE, base_sha))
        canary_before = next(item for item in assigned if item["rollout"]["cohort"] == "canary")

        # 晋级：方案绑定目标、revision+1、写修订，灰度终结且不可重复晋级。
        promote_key = uuid.uuid4().hex
        promoted = self.promote(rollout_id, key=promote_key)
        self.assertEqual(promoted.status_code, 200, promoted.text)
        pbody = promoted.json()
        self.assertEqual((pbody["status"], pbody["target"]["param_set_name"]), ("promoted", TARGET[0]))
        self.assertEqual((pbody["scheme"]["param_set_name"], pbody["scheme"]["param_set_version"], pbody["scheme"]["revision"]), (*TARGET, 3))
        self.assertEqual(self.promote(rollout_id, key=promote_key).json(), pbody)
        again = self.promote(rollout_id)
        self.assertEqual((again.status_code, again.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        for role in ("forecaster", "chief", "inspector"):
            self.assertEqual(self.promote(rollout_id, role=role).status_code, 403)
        self.assertEqual(self.promote(rollout_id, key=None).status_code, 422)
        after_promote = self.forecast(scheme_id, key=uuid.uuid4().hex)
        self.assertEqual(after_promote.status_code, 202, after_promote.text)
        promoted_detail = self.client.get(f"/api/v1/forecasts/{after_promote.json()['forecast_id']}", headers=self.forecaster).json()
        self.assertIsNone(promoted_detail["rollout"])
        self.assertEqual((promoted_detail["versions"]["param_set_name"], promoted_detail["versions"]["param_set_version"]), TARGET)

        # 回滚晋级：恢复 base、revision+1、写修订；新预报回基线，旧预报冻结版本不变。
        rollback_key = uuid.uuid4().hex
        rolled = self.rollback(rollout_id, key=rollback_key, reason="演练回滚基线")
        self.assertEqual(rolled.status_code, 200, rolled.text)
        rbody = rolled.json()
        self.assertEqual((rbody["status"], rbody["binding_changed"]), ("rolled_back", True))
        self.assertEqual((rbody["scheme"]["param_set_name"], rbody["scheme"]["param_set_version"], rbody["scheme"]["revision"]), (*BASELINE, 4))
        self.assertEqual(self.rollback(rollout_id, key=rollback_key, reason="演练回滚基线").json(), rbody)
        self.assertEqual(self.rollback(rollout_id).status_code, 409)
        for role in ("forecaster", "chief", "inspector"):
            self.assertEqual(self.rollback(rollout_id, role=role).status_code, 403)
        self.assertEqual(self.rollback(rollout_id, key=None).status_code, 422)
        after_rollback = self.forecast(scheme_id, key=uuid.uuid4().hex)
        self.assertEqual(after_rollback.status_code, 202, after_rollback.text)
        rb_detail = self.client.get(f"/api/v1/forecasts/{after_rollback.json()['forecast_id']}", headers=self.forecaster).json()
        self.assertIsNone(rb_detail["rollout"])
        self.assertEqual((rb_detail["versions"]["param_set_name"], rb_detail["versions"]["param_set_version"]), BASELINE)

        old_after = self.client.get(f"/api/v1/forecasts/{old_id}", headers=self.forecaster).json()
        self.assertEqual((old_after["versions"]["param_set_name"], old_after["versions"]["param_set_version"]), BASELINE)
        self.assertIsNone(old_after["rollout"])
        canary_after = self.client.get(f"/api/v1/forecasts/{canary_before['forecast_id']}", headers=self.forecaster).json()
        self.assertEqual((canary_after["versions"]["param_set_name"], canary_after["versions"]["yaml_sha256"]), (TARGET[0], target_sha))
        self.assertEqual(canary_after["rollout"], canary_before["rollout"])
        self.assertEqual(canary_after["versions"], canary_before["versions"])

        # 读取：所有角色可读，列表/详情一致；未知资源 404。
        for role in ("forecaster", "chief", "inspector", "admin"):
            listing = self.client.get(f"/api/v1/schemes/{scheme_id}/rollouts", headers=self.tokens[role])
            self.assertEqual(listing.status_code, 200, role)
            self.assertEqual(listing.json()["total"], 1)
            self.assertEqual(self.client.get(f"/api/v1/rollouts/{rollout_id}", headers=self.tokens[role]).json()["rollout_id"], rollout_id)
        self.assertEqual(self.client.get("/api/v1/rollouts/ro_missing", headers=self.admin).status_code, 404)
        self.assertEqual(len(self.client.get("/api/v1/rollouts?scheme_id=" + scheme_id, headers=self.admin).json()["items"]), 1)

        with closing(connect(self.settings.app_db_path)) as conn:
            row = conn.execute("SELECT * FROM version_rollouts WHERE rollout_id=?", (rollout_id,)).fetchone()
            self.assertEqual((row["status"], row["ended_by"], row["end_reason"]), ("rolled_back", "usr_admin_01", "演练回滚基线"))
            actions = [r["action"] for r in conn.execute(
                "SELECT action FROM audit_logs WHERE entity_type='rollout' AND entity_id=? ORDER BY rowid", (rollout_id,)
            ).fetchall()]
            self.assertEqual(actions, ["ROLLOUT_STARTED", "ROLLOUT_PERCENT_CHANGED", "ROLLOUT_PROMOTED", "ROLLOUT_ROLLED_BACK"])
            revisions = [r["source_action"] for r in conn.execute(
                "SELECT source_action FROM scheme_revisions WHERE scheme_id=? ORDER BY rowid", (scheme_id,)
            ).fetchall()]
            self.assertIn("ROLLOUT_PROMOTED", revisions)
            self.assertIn("ROLLOUT_ROLLED_BACK", revisions)
            self.assertTrue(verify_audit_chain(conn)["ok"])
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE forecast_rollout_assignments SET cohort='control' WHERE forecast_id=?", (canary_before["forecast_id"],))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM forecast_rollout_assignments WHERE forecast_id=?", (canary_before["forecast_id"],))
            conn.rollback()

    def test_canary_rollback_and_scheme_state_change_auto_abort(self) -> None:
        scheme = self.make_active("R4 自动结束灰度")
        scheme_id = scheme["scheme_id"]
        self.register()
        # 仅 active 方案可发起；draft 拒绝。
        extra = self.create_scheme("R4 草稿方案")
        draft_id = extra.json()["scheme_id"]
        draft_rollout = self.start(draft_id)
        self.assertEqual((draft_rollout.status_code, draft_rollout.json()["error"]["code"]), (409, "STATE_CONFLICT"))

        first = self.start(scheme_id, percent=40)
        self.assertEqual(first.status_code, 201, first.text)
        first_id = first.json()["rollout_id"]
        rolled = self.rollback(first_id, reason="灰度观察后放弃")
        self.assertEqual(rolled.status_code, 200, rolled.text)
        self.assertEqual((rolled.json()["status"], rolled.json()["binding_changed"]), ("rolled_back", False))
        self.assertEqual((rolled.json()["scheme"]["param_set_name"], rolled.json()["scheme"]["revision"]), (BASELINE[0], 2))
        self.assertEqual(self.promote(first_id).status_code, 409)
        self.assertEqual(self.canary(first_id, 50).status_code, 409)

        # 快速回滚后可重新发起；方案停用会自动结束开放灰度并保留审计链。
        second = self.start(scheme_id, percent=30)
        self.assertEqual(second.status_code, 201, second.text)
        second_id = second.json()["rollout_id"]
        deactivate = self.client.post(
            f"/api/v1/schemes/{scheme_id}/deactivate", json={"reason": "停用即终止灰度"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual(deactivate.status_code, 200, deactivate.text)
        detail = self.client.get(f"/api/v1/rollouts/{second_id}", headers=self.admin).json()
        self.assertEqual(detail["status"], "rolled_back")
        self.assertIn("SCHEME_DEACTIVATED", detail["end_reason"])
        self.assertEqual(self.start(scheme_id, percent=30).status_code, 409)
        # 已产生灰度记录的方案不可删除（先停用也不得物理清理历史）。
        delete = self.client.request(
            "DELETE", f"/api/v1/schemes/{scheme_id}", json={"reason": "尝试删除有灰度历史的方案"},
            headers={**self.admin, "Idempotency-Key": uuid.uuid4().hex},
        )
        self.assertEqual((delete.status_code, delete.json()["error"]["code"]), (409, "STATE_CONFLICT"))
        with closing(connect(self.settings.app_db_path)) as conn:
            auto = conn.execute(
                "SELECT * FROM audit_logs WHERE action='ROLLOUT_ROLLED_BACK' AND entity_id=? ORDER BY rowid DESC LIMIT 1", (second_id,)
            ).fetchone()
            self.assertEqual((auto["from_state"], auto["to_state"]), ("canary", "rolled_back"))
            details = yaml.safe_load(auto["details_json"])
            self.assertEqual((details["automatic"], details["trigger"]), (True, "SCHEME_DEACTIVATED"))
            self.assertTrue(verify_audit_chain(conn)["ok"])

    def test_model_service_verifies_and_uses_runtime_registered_yaml(self) -> None:
        self.register()
        with closing(connect(self.settings.app_db_path)) as conn:
            artifact = conn.execute(
                "SELECT yaml_text,yaml_sha256 FROM param_set_artifacts WHERE name=? AND version=?", TARGET
            ).fetchone()
        yaml_text, yaml_sha = artifact["yaml_text"], artifact["yaml_sha256"]
        headers = {"X-Internal-Token": self.settings.internal_token}
        base_input = {
            "rain_mm": [10.0, 20.0, 5.0, 0.0], "evap_mm": [1.0, 2.0, 1.0, 0.5],
            "state0": {"WU": 20.0, "WL": 24.3, "WD": 0.0, "S": 25.0},
        }

        def payload(request_id: str, name: str, version: str, sha: str | None, text: str | None) -> dict:
            params = {
                "model": "xaj", "model_version": "1.0.0", "param_set": name, "param_set_version": version,
            }
            if sha is not None:
                params["param_set_sha256"] = sha
            if text is not None:
                params["param_set_yaml"] = text
            return {"request_id": request_id, "basin": "qinghe", "params": params, "input": base_input}

        with TestClient(create_model_app(self.settings)) as model_client:
            # 同一输入下，基线版本与运行期登记版本都能计算出完整结果，且过程线不同。
            def run(request_id: str, body: dict) -> dict:
                submitted = model_client.post("/api/v1/models/xaj/run", json=body, headers=headers)
                self.assertEqual(submitted.status_code, 202, submitted.text)
                status_url = submitted.json()["status_url"]
                for _ in range(400):
                    job = model_client.get(status_url, headers=headers).json()
                    if job["status"] in ("succeeded", "failed"):
                        self.assertEqual(job["status"], "succeeded", job)
                        return job["result"]
                self.fail("模型作业未在测试等待上限内结束")

            base_result = run("r4-model-base-0001", payload("r4-model-base-0001", *BASELINE, None, None))
            target_result = run("r4-model-target-0001", payload("r4-model-target-0001", *TARGET, yaml_sha, yaml_text))
            self.assertEqual(len(target_result["points"]), 4)
            self.assertEqual(len(target_result["state_end"]), 7)
            # 仅传文件的旧契约：仍按磁盘文件解析，不能使用运行期 YAML 的值。
            self.assertNotEqual(target_result["points"], base_result["points"])

            tampered = yaml_text.replace("K: 0.85", "K: 0.86")
            cases = [
                payload("r4-model-badsha-0001", *TARGET, "0" * 64, yaml_text),
                payload("r4-model-badtext-0001", *TARGET, yaml_sha, tampered),
                payload("r4-model-badname-0001", "other-name", TARGET[1], yaml_sha, yaml_text),
                payload("r4-model-badver-0001", TARGET[0], "9.9.9", yaml_sha, yaml_text),
                payload("r4-model-onlysha-0001", *TARGET, yaml_sha, None),
                payload("r4-model-onlyyaml-0001", *TARGET, None, yaml_text),
            ]
            for body in cases:
                rejected = model_client.post("/api/v1/models/xaj/run", json=body, headers=headers)
                self.assertEqual(rejected.status_code, 422, (body["request_id"], rejected.text))
                self.assertEqual(rejected.json()["error"]["code"], "VALIDATION_ERROR", body["request_id"])


if __name__ == "__main__":
    unittest.main()

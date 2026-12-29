#!/usr/bin/env python3
"""R4 管理员 API 演示：运行期登记参数集新版本 → 灰度/调整/晋升/回滚。

使用独立临时数据库与真实模型服务子进程，不修改 var/ 正式数据与冻结配置。
运行：python -X utf8 scripts/demo_r4_rollout.py
"""
from __future__ import annotations

import hashlib
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from qinghe.api import create_app  # noqa: E402
from qinghe.governance import verify_audit_chain  # noqa: E402
from qinghe.settings import Settings  # noqa: E402
from qinghe.storage import connect  # noqa: E402

PASSWORD = "R4-Demo-Bootstrap-Pass#1"
TOKEN = "r4-demo-internal-token-only"
BASELINE_FILE = ROOT / "configs" / "params" / "qinghe" / "calib-2023A.yaml"
BASELINE = ("calib-2023A", "1.0.0")
TARGET = ("calib-2024-rollout", "2.0.0")


def log(message: str) -> None:
    print(message, flush=True)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def target_yaml() -> str:
    doc = yaml.safe_load(BASELINE_FILE.read_text(encoding="utf-8"))
    doc["name"] = TARGET[0]
    doc["version"] = TARGET[1]
    doc["parameters"]["K"] = 0.85
    doc["parameters"]["WLM"] = 60.0
    return yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)


def start_model_service(tmp: Path) -> tuple[subprocess.Popen[str], str]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    env["QINGHE_MODEL_DB_PATH"] = str(tmp / "model.sqlite3")
    env["QINGHE_INTERNAL_TOKEN"] = TOKEN
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "qinghe.model_service:create_app", "--factory",
            "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning",
        ],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )
    deadline = time.monotonic() + 20.0
    last_error = ""
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            detail = proc.stderr.read() if proc.stderr else ""
            raise RuntimeError("模型服务子进程提前退出: " + detail)
        request = urllib.request.Request(
            base_url + "/health", headers={"X-Internal-Token": TOKEN}
        )
        try:
            with urllib.request.urlopen(request, timeout=0.5) as response:
                if response.status == 200:
                    return proc, base_url
                last_error = f"{response.status} {response.read()[:100]!r}"
        except (urllib.error.URLError, OSError) as exc:
            last_error = str(exc)
        time.sleep(0.05)
    proc.terminate()
    raise RuntimeError("模型服务未在 20s 内就绪: " + last_error)


def demo() -> None:
    tmp = ROOT / "_work" / f"r4-demo-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True, exist_ok=False)
    proc: subprocess.Popen[str] | None = None
    client: TestClient | None = None
    try:
        proc, model_url = start_model_service(tmp)
        log(f"[1] 真实模型服务已就绪: {model_url}")
        settings = Settings(
            app_db_path=tmp / "app.sqlite3", model_jobs_db_path=tmp / "model.sqlite3",
            model_url=model_url, internal_token=TOKEN, session_ttl_minutes=30,
            bootstrap_password=PASSWORD, password_iterations=1000,
            model_request_timeout_seconds=3.0, forecast_worker_enabled=True,
            forecast_poll_interval_seconds=0.02, forecast_job_timeout_seconds=15.0,
            forecast_idle_wait_seconds=0.03,
        )
        client = TestClient(create_app(settings))
        client.__enter__()
        tokens: dict[str, dict[str, str]] = {}
        for role in ("admin", "forecaster", "chief", "inspector"):
            login = client.post("/api/v1/auth/login", json={"username": role, "password": PASSWORD})
            require(login.status_code == 200, f"登录失败 {role}: {login.text}")
            tokens[role] = {"Authorization": "Bearer " + login.json()["access_token"]}
        admin = tokens["admin"]
        forecaster = tokens["forecaster"]

        def key() -> str:
            return uuid.uuid4().hex

        def forecast_once(label: str) -> dict:
            accepted = client.post(
                "/api/v1/forecasts",
                json={"scheme_id": scheme_id, "forecast_kind": "historical_replay", "input": {"event_id": "event1"}},
                headers={**forecaster, "Idempotency-Key": key()},
            )
            require(accepted.status_code == 202, f"{label} 起报失败: {accepted.text}")
            forecast_id = accepted.json()["forecast_id"]
            deadline = time.monotonic() + 20.0
            detail: dict = {}
            while time.monotonic() < deadline:
                response = client.get(f"/api/v1/forecasts/{forecast_id}", headers=forecaster)
                require(response.status_code == 200, response.text)
                detail = response.json()
                if detail["task_status"] in ("succeeded", "failed"):
                    break
                time.sleep(0.02)
            require(detail.get("task_status") == "succeeded", f"{label} 预报未成功: {detail.get('task_status')} {detail.get('error')}")
            return detail

        # 活动方案与灰度前的基线预报。
        created = client.post(
            "/api/v1/schemes",
            json={
                "name": "R4 管理员 API 演示方案", "basin_id": "qinghe", "model_name": "xaj",
                "model_version": "1.0.0", "param_set_name": BASELINE[0], "param_set_version": BASELINE[1],
                "schedule_mode": "manual",
            },
            headers={**admin, "Idempotency-Key": key()},
        )
        require(created.status_code == 201, f"创建方案失败: {created.text}")
        scheme_id = created.json()["scheme_id"]
        activated = client.post(
            f"/api/v1/schemes/{scheme_id}/activate", json={"reason": "R4 演示初始启用"},
            headers={**admin, "Idempotency-Key": key()},
        )
        require(activated.status_code == 200, f"激活方案失败: {activated.text}")
        baseline_forecast = forecast_once("基线预报")
        log(
            f"[2] 活动方案 {scheme_id} 已启用；灰度前预报 {baseline_forecast['forecast_id']} "
            f"冻结参数集 {baseline_forecast['versions']['param_set_name']}@{baseline_forecast['versions']['param_set_version']}，rollout={baseline_forecast['rollout']}"
        )

        # 运行期登记只读参数集新版本。
        yaml_text = target_yaml()
        expected_sha = hashlib.sha256(yaml_text.encode("utf-8")).hexdigest()
        register_key = key()
        register_body = {"yaml_text": yaml_text, "reason": "演示运行期登记目标率定版本"}
        registered = client.post(
            "/api/v1/param-sets", json=register_body, headers={**admin, "Idempotency-Key": register_key}
        )
        require(registered.status_code == 201, f"参数集登记失败: {registered.text}")
        param = registered.json()
        require(param["yaml_sha256"] == expected_sha and param["source"] == "runtime", "登记响应不符合预期")
        replay = client.post(
            "/api/v1/param-sets", json=register_body, headers={**admin, "Idempotency-Key": register_key}
        )
        require(replay.status_code == 201 and replay.json() == param, "幂等重放不一致")
        duplicate = client.post(
            "/api/v1/param-sets", json=register_body, headers={**admin, "Idempotency-Key": key()}
        )
        require(duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "VERSION_CONFLICT", "重复版本未被拒绝")
        log(
            f"[3] 登记参数集 {param['name']}@{param['version']} source={param['source']} sha256={param['yaml_sha256'][:16]}… "
            f"audit={param['audit_id']}；幂等重放=201 同结果，重复版本=409 VERSION_CONFLICT"
        )

        # 发起 50% 灰度并调整到 70%。
        started = client.post(
            f"/api/v1/schemes/{scheme_id}/rollouts",
            json={
                "target_model_name": "xaj", "target_model_version": "1.0.0",
                "target_param_set_name": TARGET[0], "target_param_set_version": TARGET[1],
                "canary_percent": 50, "reason": "演示开始小流量灰度",
            },
            headers={**admin, "Idempotency-Key": key()},
        )
        require(started.status_code == 201, f"灰度启动失败: {started.text}")
        rollout = started.json()
        rollout_id = rollout["rollout_id"]
        require(rollout["status"] == "canary" and rollout["canary_percent"] == 50, "灰度启动响应不符合预期")
        changed = client.post(
            f"/api/v1/rollouts/{rollout_id}/canary",
            json={"canary_percent": 70, "reason": "演示扩大灰度比例"},
            headers={**admin, "Idempotency-Key": key()},
        )
        require(changed.status_code == 200 and changed.json()["canary_percent"] == 70, f"调整比例失败: {changed.text}")
        log(
            f"[4] 灰度 {rollout_id} 已启动 status=canary 50%→70%；base={rollout['base']['param_set_name']}@{rollout['base']['param_set_version']} "
            f"target={rollout['target']['param_set_name']}@{rollout['target']['param_set_version']}"
        )

        # 真实 worker 执行；新预报按稳定散列分桶，命中目标组须通过模型服务 YAML 校验。
        canary_detail: dict | None = None
        control_detail: dict | None = None
        for _ in range(30):
            detail = forecast_once("灰度预报")
            assignment = detail["rollout"]
            require(assignment is not None and assignment["rollout_id"] == rollout_id, "灰度预报缺少分配")
            expected_bucket = int.from_bytes(
                hashlib.sha256(f"{rollout_id}:{detail['forecast_id']}".encode()).digest()[:4], "big"
            ) % 100
            require(assignment["bucket"] == expected_bucket, "分桶结果不符合稳定散列")
            if assignment["cohort"] == "canary":
                require(
                    (detail["versions"]["param_set_name"], detail["versions"]["param_set_version"], detail["versions"]["yaml_sha256"])
                    == (*TARGET, expected_sha),
                    "canary 组冻结版本或指纹错误",
                )
                canary_detail = canary_detail or detail
            else:
                require(assignment["cohort"] == "control", "未知 cohort")
                require(
                    (detail["versions"]["param_set_name"], detail["versions"]["param_set_version"])
                    == BASELINE,
                    "control 组冻结版本错误",
                )
                control_detail = control_detail or detail
            if canary_detail and control_detail:
                break
        require(canary_detail is not None and control_detail is not None, "未同时观察到 canary/control 两组")
        log(
            f"[5] 灰度期真实模型调用成功：canary 预报 {canary_detail['forecast_id']} bucket={canary_detail['rollout']['bucket']} "
            f"冻结 {TARGET[0]}@{TARGET[1]}（模型服务已校验 YAML/SHA）；control 预报 {control_detail['forecast_id']} "
            f"bucket={control_detail['rollout']['bucket']} 沿用 {BASELINE[0]}@{BASELINE[1]}"
        )

        # 晋升：绑定切到目标，旧 canary 预报保持冻结。
        promoted = client.post(
            f"/api/v1/rollouts/{rollout_id}/promote", json={"reason": "演示灰度达标转全量"},
            headers={**admin, "Idempotency-Key": key()},
        )
        require(promoted.status_code == 200, f"晋升失败: {promoted.text}")
        promoted_body = promoted.json()
        require(
            promoted_body["status"] == "promoted"
            and promoted_body["scheme"]["param_set_name"] == TARGET[0]
            and promoted_body["scheme"]["param_set_version"] == TARGET[1],
            "晋升后绑定不符合预期",
        )
        after_promote = forecast_once("晋升后预报")
        require(
            after_promote["rollout"] is None
            and after_promote["versions"]["param_set_name"] == TARGET[0]
            and after_promote["versions"]["param_set_version"] == TARGET[1],
            "晋升后新预报未固定目标版本",
        )
        frozen_check = client.get(f"/api/v1/forecasts/{canary_detail['forecast_id']}", headers=forecaster).json()
        require(frozen_check["versions"] == canary_detail["versions"] and frozen_check["rollout"] == canary_detail["rollout"], "历史预报被追溯修改")
        log(
            f"[6] 晋升成功 status=promoted 绑定={TARGET[0]}@{TARGET[1]} 修订={promoted_body['scheme']['revision']}；"
            f"晋升后预报 {after_promote['forecast_id']} 使用目标版本、rollout=null；历史 canary 预报冻结不变"
        )

        # 回滚已晋升灰度：恢复基线并生成新修订。
        rolled = client.post(
            f"/api/v1/rollouts/{rollout_id}/rollback", json={"reason": "演示演练回滚到基线"},
            headers={**admin, "Idempotency-Key": key()},
        )
        require(rolled.status_code == 200, f"回滚失败: {rolled.text}")
        rolled_body = rolled.json()
        require(
            rolled_body["status"] == "rolled_back" and rolled_body["binding_changed"] is True
            and rolled_body["scheme"]["param_set_name"] == BASELINE[0]
            and rolled_body["scheme"]["param_set_version"] == BASELINE[1],
            "已晋升灰度回滚后绑定不符合预期",
        )
        after_rollback = forecast_once("回滚后预报")
        require(
            after_rollback["rollout"] is None
            and after_rollback["versions"]["param_set_name"] == BASELINE[0]
            and after_rollback["versions"]["param_set_version"] == BASELINE[1],
            "回滚后新预报未恢复基线版本",
        )
        old_after = client.get(f"/api/v1/forecasts/{baseline_forecast['forecast_id']}", headers=forecaster).json()
        require(old_after["versions"] == baseline_forecast["versions"], "基线旧预报被追溯修改")
        log(
            f"[7] 晋升后回滚成功 status=rolled_back binding_changed=true 绑定恢复={BASELINE[0]}@{BASELINE[1]} "
            f"修订={rolled_body['scheme']['revision']}；回滚后预报 {after_rollback['forecast_id']} 使用基线，旧预报均不变"
        )

        # canary 阶段直接回滚：只终止灰度，不改绑定。
        second = client.post(
            f"/api/v1/schemes/{scheme_id}/rollouts",
            json={
                "target_model_name": "xaj", "target_model_version": "1.0.0",
                "target_param_set_name": TARGET[0], "target_param_set_version": TARGET[1],
                "canary_percent": 40, "reason": "演示第二次灰度",
            },
            headers={**admin, "Idempotency-Key": key()},
        )
        require(second.status_code == 201, f"第二次灰度启动失败: {second.text}")
        second_id = second.json()["rollout_id"]
        stop = client.post(
            f"/api/v1/rollouts/{second_id}/rollback", json={"reason": "演示灰度观察后直接放弃"},
            headers={**admin, "Idempotency-Key": key()},
        )
        require(stop.status_code == 200, f"灰度阶段回滚失败: {stop.text}")
        stop_body = stop.json()
        require(
            stop_body["status"] == "rolled_back" and stop_body["binding_changed"] is False
            and stop_body["scheme"]["param_set_name"] == BASELINE[0]
            and stop_body["scheme"]["revision"] == rolled_body["scheme"]["revision"],
            "canary 阶段回滚不应改变方案绑定或生成新修订",
        )
        log(
            f"[8] canary 阶段直接回滚成功 status=rolled_back binding_changed=false 方案仍绑定基线、修订不变（{stop_body['scheme']['revision']}）"
        )

        # 四角色只读查询与审计链。
        for role in ("admin", "forecaster", "chief", "inspector"):
            listing = client.get(f"/api/v1/rollouts?scheme_id={scheme_id}", headers=tokens[role])
            require(listing.status_code == 200 and listing.json()["total"] == 2, f"{role} 灰度列表读取失败")
        with closing(connect(str(settings.app_db_path))) as conn:
            audit_ok = verify_audit_chain(conn)["ok"]
            actions = [row["action"] for row in conn.execute(
                "SELECT action FROM audit_logs WHERE entity_type='rollout' ORDER BY rowid"
            ).fetchall()]
        require(audit_ok, "审计链校验失败")
        log(f"[9] 四角色只读灰度列表 total=2；审计链 ok=true；灰度审计动作序列={actions}")
        log("R4_DEMO_OK 登记/幂等/灰度/分桶/真实模型校验/晋升/回滚/历史冻结/审计全部通过")
    finally:
        if client is not None:
            client.__exit__(None, None, None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            if proc.stderr is not None:
                proc.stderr.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        demo()
    except Exception as exc:  # noqa: BLE001
        print(f"R4_DEMO_FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise

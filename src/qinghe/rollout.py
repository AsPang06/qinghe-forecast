"""R4：参数版本运行期登记、方案灰度发布/晋级/回滚与审计。

所有写路径沿用单事务（BEGIN IMMEDIATE）、幂等键、哈希链审计与只读历史约束。
灰度按新预报确定性分桶：bucket=SHA-256(rollout_id:forecast_id) mod 100，
bucket < canary_percent 进入目标版本，否则走方案原绑定；分桶与命中的版本
作为不可变分配随预报一起落库，回滚/晋级只影响回滚之后新建的预报。
"""
from __future__ import annotations

import hashlib
import re
from contextlib import closing
from typing import Any, Literal

import xaj

from .config import ConfigError, load_param_set_text
from .errors import ApiError
from .governance import (
    Actor, _record_scheme_revision, append_audit, new_id, payload_hash, read_idempotent,
    save_idempotent, scheme_view, validate_idempotency_key, validation_error,
)
from .registry import verify_registered_param_set
from .security import sha256_bytes
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json

PARAM_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SEMVER_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def _clean_reason(reason: Any, field: str = "reason") -> str:
    cleaned = str(reason or "").strip()
    if len(cleaned) < 2:
        raise validation_error(field, "too_short", "原因去除空白后至少 2 个字符")
    if len(cleaned) > 500:
        raise validation_error(field, "too_long")
    return cleaned


def _param_set_view(row: Any, artifact: Any | None = None) -> dict[str, Any]:
    return {
        "name": row["name"],
        "version": row["version"],
        "yaml_sha256": row["yaml_sha256"],
        "parameters": parse_json(row["parameters_json"]),
        "provenance": parse_json(row["provenance_json"]) or {},
        "source": artifact["source"] if artifact is not None else "bootstrap",
        "registered_by": artifact["registered_by"] if artifact is not None else None,
        "registered_at": row["registered_at"],
    }


def register_param_set(
    db_path: str, actor: Actor, payload: dict[str, Any], key: str | None, request_id: str
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """登记新的只读参数集版本；同名同版本永久只读，异键重复登记返回 409。"""

    idem_key = validate_idempotency_key(key)
    yaml_text = payload["yaml_text"]
    cleaned_reason = _clean_reason(payload["reason"])
    request_sha = payload_hash({"yaml_text": yaml_text, "reason": payload["reason"]})
    scope = "param_set.register"
    try:
        param_set = load_param_set_text(yaml_text, source="<uploaded>", expected_sha256=None)
    except ConfigError as exc:
        raise ApiError(
            422, "VALIDATION_ERROR", "参数集 YAML 校验失败",
            {"issues": [{"field": "yaml_text", "reason": "invalid_parameter_set", "message": str(exc)}]},
        ) from None
    issues: list[dict[str, str]] = []
    if not PARAM_NAME_PATTERN.fullmatch(param_set.name):
        issues.append({"field": "name", "reason": "invalid_format"})
    if not SEMVER_PATTERN.fullmatch(param_set.version):
        issues.append({"field": "version", "reason": "invalid_version"})
    if issues:
        raise ApiError(422, "VALIDATION_ERROR", "参数集名称或版本格式不合法", {"issues": issues})
    now = now_utc()
    parameters_json = canonical_json(dict(param_set.parameters))
    provenance_json = canonical_json(dict(param_set.provenance))
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cached = read_idempotent(conn, actor.user_id or "", scope, idem_key, request_sha)
            if cached is not None:
                conn.rollback()
                return cached
            existing = conn.execute(
                "SELECT 1 FROM param_sets WHERE name=? AND version=?", (param_set.name, param_set.version)
            ).fetchone()
            if existing is not None:
                raise ApiError(
                    409, "VERSION_CONFLICT", "该参数集版本已登记且只读；如需变更请使用新的版本号",
                    {"name": param_set.name, "version": param_set.version},
                )
            conn.execute(
                """INSERT INTO param_sets(name,version,file_name,yaml_sha256,parameters_json,provenance_json,registered_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (
                    param_set.name, param_set.version, f"registered-{param_set.sha256[:12]}.yaml",
                    param_set.sha256, parameters_json, provenance_json, now,
                ),
            )
            conn.execute(
                """INSERT INTO param_set_artifacts(name,version,yaml_text,yaml_sha256,source,registered_by,request_id)
                   VALUES(?,?,?,?, 'runtime', ?,?)""",
                (param_set.name, param_set.version, yaml_text, param_set.sha256, actor.user_id, request_id),
            )
            audit_id = append_audit(
                conn, actor=actor, action="PARAM_SET_REGISTERED", entity_type="param_set",
                entity_id=f"{param_set.name}@{param_set.version}", from_state=None, to_state="registered",
                reason=cleaned_reason,
                details={
                    "name": param_set.name, "version": param_set.version, "yaml_sha256": param_set.sha256,
                    "source": "runtime",
                },
                request_id=request_id, occurred_at=now,
            )
            row = conn.execute(
                "SELECT * FROM param_sets WHERE name=? AND version=?", (param_set.name, param_set.version)
            ).fetchone()
            artifact = conn.execute(
                "SELECT * FROM param_set_artifacts WHERE name=? AND version=?", (param_set.name, param_set.version)
            ).fetchone()
            body = {**_param_set_view(row, artifact), "audit_id": audit_id, "request_id": request_id}
            headers = {"Location": f"/api/v1/param-sets/{param_set.name}/{param_set.version}"}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 201, body, headers, now)
            conn.commit()
            return 201, body, headers
        except BaseException:
            conn.rollback()
            raise


def param_set_view(row: Any, artifact: Any | None = None) -> dict[str, Any]:
    return _param_set_view(row, artifact)


def rollout_view(row: Any) -> dict[str, Any]:
    return {
        "rollout_id": row["rollout_id"],
        "scheme_id": row["scheme_id"],
        "status": row["status"],
        "canary_percent": int(row["canary_percent"]),
        "base": {
            "model_name": row["base_model_name"], "model_version": row["base_model_version"],
            "param_set_name": row["base_param_set_name"], "param_set_version": row["base_param_set_version"],
            "yaml_sha256": row["base_yaml_sha256"],
        },
        "target": {
            "model_name": row["target_model_name"], "model_version": row["target_model_version"],
            "param_set_name": row["target_param_set_name"], "param_set_version": row["target_param_set_version"],
            "yaml_sha256": row["target_yaml_sha256"],
        },
        "started_by": row["started_by"],
        "started_at": row["started_at"],
        "reason": row["reason"],
        "request_id": row["request_id"],
        "ended_at": row["ended_at"],
        "ended_by": row["ended_by"],
        "end_reason": row["end_reason"],
    }


def _rollout_or_404(conn: Any, rollout_id: str) -> Any:
    row = conn.execute("SELECT * FROM version_rollouts WHERE rollout_id=?", (rollout_id,)).fetchone()
    if row is None:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的版本灰度记录不存在")
    return row


def _scheme_or_404(conn: Any, scheme_id: str, message: str = "请求的方案不存在") -> Any:
    row = conn.execute(
        """SELECT s.* FROM schemes s WHERE s.scheme_id=?
           AND NOT EXISTS (SELECT 1 FROM scheme_deletions d WHERE d.scheme_id=s.scheme_id)""",
        (scheme_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "RESOURCE_NOT_FOUND", message)
    return row


def _verify_model_reference(conn: Any, name: str, version: str, field: str = "target_model_version") -> Any:
    row = conn.execute(
        "SELECT * FROM model_versions WHERE name=? AND version=?", (name, version)
    ).fetchone()
    if row is None or name != "xaj" or version != xaj.__version__:
        raise validation_error(field, "unknown_model_version", "仅能绑定当前已登记且代码摘要一致的模型版本")
    try:
        if row["code_sha256"] != sha256_bytes(xaj.__file__):
            raise ValueError("model code checksum mismatch")
    except (OSError, ValueError):
        raise validation_error(field, "model_registry_unverified", "模型代码摘要与登记不一致") from None
    return row


def _verify_param_reference(conn: Any, name: str, version: str, field: str) -> Any:
    try:
        _, row = verify_registered_param_set(conn, name, version)
        return row
    except ValueError:
        exists = conn.execute(
            "SELECT 1 FROM param_sets WHERE name=? AND version=?", (name, version)
        ).fetchone()
        if exists is None:
            raise validation_error(field, "unknown_parameter_set_version", "引用的参数集版本未登记") from None
        raise validation_error(field, "parameter_registry_unverified", "参数登记内容摘要校验不一致") from None


def list_rollouts(db_path: str, *, scheme_id: str | None = None, rollout_id: str | None = None) -> list[dict[str, Any]]:
    with closing(connect(db_path)) as conn:
        if rollout_id is not None:
            rows = conn.execute("SELECT * FROM version_rollouts WHERE rollout_id=?", (rollout_id,)).fetchall()
        elif scheme_id is not None:
            rows = conn.execute(
                "SELECT * FROM version_rollouts WHERE scheme_id=? ORDER BY started_at DESC, rowid DESC", (scheme_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM version_rollouts ORDER BY started_at DESC, rowid DESC").fetchall()
    return [rollout_view(row) for row in rows]


def start_rollout(
    db_path: str, actor: Actor, scheme_id: str, payload: dict[str, Any], key: str | None, request_id: str
) -> tuple[int, dict[str, Any], dict[str, str]]:
    idem_key = validate_idempotency_key(key)
    cleaned_reason = _clean_reason(payload["reason"])
    request_sha = payload_hash({"scheme_id": scheme_id, **payload})
    scope = f"rollout.start:{scheme_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cached = read_idempotent(conn, actor.user_id or "", scope, idem_key, request_sha)
            if cached is not None:
                conn.rollback()
                return cached
            scheme = _scheme_or_404(conn, scheme_id)
            if scheme["status"] != "active":
                raise ApiError(
                    409, "STATE_CONFLICT", "仅当前生效方案可开始版本灰度",
                    {"current_status": scheme["status"]},
                )
            _verify_model_reference(conn, scheme["model_name"], scheme["model_version"], "scheme.model_version")
            base_param = _verify_param_reference(
                conn, scheme["param_set_name"], scheme["param_set_version"], "scheme.param_set_version"
            )
            target_model_version = payload["target_model_version"]
            target_param_name = payload["target_param_set_name"]
            target_param_version = payload["target_param_set_version"]
            _verify_model_reference(conn, payload["target_model_name"], target_model_version)
            target_param = _verify_param_reference(conn, target_param_name, target_param_version, "target_param_set_version")
            if (
                scheme["model_name"], scheme["model_version"], scheme["param_set_name"], scheme["param_set_version"]
            ) == (payload["target_model_name"], target_model_version, target_param_name, target_param_version):
                raise validation_error("target_param_set_version", "target_same_as_base", "灰度目标不能与方案当前绑定完全相同")
            open_row = conn.execute(
                "SELECT rollout_id FROM version_rollouts WHERE scheme_id=? AND status='canary'", (scheme_id,)
            ).fetchone()
            if open_row is not None:
                raise ApiError(
                    409, "STATE_CONFLICT", "该方案已有进行中的版本灰度",
                    {"rollout_id": open_row["rollout_id"]},
                )
            now = now_utc()
            rollout_id = new_id("ro_", 16)
            conn.execute(
                """INSERT INTO version_rollouts(
                       rollout_id,scheme_id,status,canary_percent,
                       base_model_name,base_model_version,base_param_set_name,base_param_set_version,base_yaml_sha256,
                       target_model_name,target_model_version,target_param_set_name,target_param_set_version,target_yaml_sha256,
                       started_by,started_at,reason,request_id)
                   VALUES(?,?,'canary',?, ?,?,?,?,?, ?,?,?,?,?, ?,?,?,?)""",
                (
                    rollout_id, scheme_id, int(payload["canary_percent"]),
                    scheme["model_name"], scheme["model_version"], scheme["param_set_name"],
                    scheme["param_set_version"], base_param["yaml_sha256"],
                    payload["target_model_name"], target_model_version, target_param_name,
                    target_param_version, target_param["yaml_sha256"],
                    actor.user_id, now, cleaned_reason, request_id,
                ),
            )
            audit_id = append_audit(
                conn, actor=actor, action="ROLLOUT_STARTED", entity_type="rollout", entity_id=rollout_id,
                from_state=None, to_state="canary", reason=cleaned_reason,
                details={
                    "scheme_id": scheme_id, "canary_percent": int(payload["canary_percent"]),
                    "base_param_set": f"{scheme['param_set_name']}@{scheme['param_set_version']}",
                    "target_param_set": f"{target_param_name}@{target_param_version}",
                    "target_yaml_sha256": target_param["yaml_sha256"],
                },
                request_id=request_id, occurred_at=now,
            )
            row = _rollout_or_404(conn, rollout_id)
            body = {**rollout_view(row), "audit_id": audit_id}
            headers = {"Location": f"/api/v1/rollouts/{rollout_id}"}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 201, body, headers, now)
            conn.commit()
            return 201, body, headers
        except BaseException:
            conn.rollback()
            raise


def change_canary_percent(
    db_path: str, actor: Actor, rollout_id: str, payload: dict[str, Any], key: str | None, request_id: str
) -> tuple[int, dict[str, Any], dict[str, str]]:
    idem_key = validate_idempotency_key(key)
    cleaned_reason = _clean_reason(payload["reason"])
    percent = int(payload["canary_percent"])
    request_sha = payload_hash({"rollout_id": rollout_id, "canary_percent": percent, "reason": payload["reason"]})
    scope = f"rollout.canary:{rollout_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cached = read_idempotent(conn, actor.user_id or "", scope, idem_key, request_sha)
            if cached is not None:
                conn.rollback()
                return cached
            row = _rollout_or_404(conn, rollout_id)
            if row["status"] != "canary":
                raise ApiError(
                    409, "STATE_CONFLICT", "仅进行中的灰度可调整比例",
                    {"current_status": row["status"]},
                )
            if int(row["canary_percent"]) == percent:
                raise validation_error("canary_percent", "unchanged", "新比例与当前灰度比例相同")
            now = now_utc()
            conn.execute(
                "UPDATE version_rollouts SET canary_percent=? WHERE rollout_id=? AND status='canary'",
                (percent, rollout_id),
            )
            audit_id = append_audit(
                conn, actor=actor, action="ROLLOUT_PERCENT_CHANGED", entity_type="rollout", entity_id=rollout_id,
                from_state=str(int(row["canary_percent"])), to_state=str(percent), reason=cleaned_reason,
                details={"scheme_id": row["scheme_id"]}, request_id=request_id, occurred_at=now,
            )
            updated = _rollout_or_404(conn, rollout_id)
            body = {**rollout_view(updated), "audit_id": audit_id}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, {}, now)
            conn.commit()
            return 200, body, {}
        except BaseException:
            conn.rollback()
            raise


def promote_rollout(
    db_path: str, actor: Actor, rollout_id: str, reason: str, key: str | None, request_id: str
) -> tuple[int, dict[str, Any], dict[str, str]]:
    idem_key = validate_idempotency_key(key)
    cleaned_reason = _clean_reason(reason)
    request_sha = payload_hash({"rollout_id": rollout_id, "reason": reason})
    scope = f"rollout.promote:{rollout_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cached = read_idempotent(conn, actor.user_id or "", scope, idem_key, request_sha)
            if cached is not None:
                conn.rollback()
                return cached
            row = _rollout_or_404(conn, rollout_id)
            if row["status"] != "canary":
                raise ApiError(
                    409, "STATE_CONFLICT", "仅进行中的灰度可晋级为全量绑定",
                    {"current_status": row["status"]},
                )
            scheme = _scheme_or_404(conn, row["scheme_id"], "灰度关联的方案不存在")
            current_binding = (
                scheme["model_name"], scheme["model_version"],
                scheme["param_set_name"], scheme["param_set_version"],
            )
            base_binding = (
                row["base_model_name"], row["base_model_version"],
                row["base_param_set_name"], row["base_param_set_version"],
            )
            if current_binding != base_binding:
                raise ApiError(
                    409, "STATE_CONFLICT", "方案当前绑定已变化，不能晋级该灰度",
                    {"current_binding": list(current_binding), "rollout_base": list(base_binding)},
                )
            _verify_model_reference(conn, row["target_model_name"], row["target_model_version"], "target_model_version")
            _verify_param_reference(conn, row["target_param_set_name"], row["target_param_set_version"], "target_param_set_version")
            now = now_utc()
            revision_before = int(scheme["revision"])
            conn.execute(
                """UPDATE schemes SET model_name=?,model_version=?,param_set_name=?,param_set_version=?,
                          revision=revision+1 WHERE scheme_id=?""",
                (row["target_model_name"], row["target_model_version"], row["target_param_set_name"],
                 row["target_param_set_version"], row["scheme_id"]),
            )
            _record_scheme_revision(conn, row["scheme_id"], "ROLLOUT_PROMOTED", now)
            conn.execute(
                "UPDATE version_rollouts SET status='promoted', ended_at=?, ended_by=?, end_reason=? WHERE rollout_id=? AND status='canary'",
                (now, actor.user_id, cleaned_reason, rollout_id),
            )
            audit_id = append_audit(
                conn, actor=actor, action="ROLLOUT_PROMOTED", entity_type="rollout", entity_id=rollout_id,
                from_state="canary", to_state="promoted", reason=cleaned_reason,
                details={
                    "scheme_id": row["scheme_id"], "revision_before": revision_before,
                    "revision_after": revision_before + 1,
                    "previous_binding": list(base_binding),
                    "new_binding": [row["target_model_name"], row["target_model_version"],
                                    row["target_param_set_name"], row["target_param_set_version"]],
                },
                request_id=request_id, occurred_at=now,
            )
            updated = _rollout_or_404(conn, rollout_id)
            scheme_after = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (row["scheme_id"],)).fetchone()
            body = {**rollout_view(updated), "scheme": scheme_view(scheme_after), "audit_id": audit_id}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, {}, now)
            conn.commit()
            return 200, body, {}
        except BaseException:
            conn.rollback()
            raise


def rollback_rollout(
    db_path: str, actor: Actor, rollout_id: str, reason: str, key: str | None, request_id: str
) -> tuple[int, dict[str, Any], dict[str, str]]:
    idem_key = validate_idempotency_key(key)
    cleaned_reason = _clean_reason(reason)
    request_sha = payload_hash({"rollout_id": rollout_id, "reason": reason})
    scope = f"rollout.rollback:{rollout_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cached = read_idempotent(conn, actor.user_id or "", scope, idem_key, request_sha)
            if cached is not None:
                conn.rollback()
                return cached
            row = _rollout_or_404(conn, rollout_id)
            if row["status"] not in ("canary", "promoted"):
                raise ApiError(
                    409, "STATE_CONFLICT", "该灰度已结束，不能重复回滚",
                    {"current_status": row["status"]},
                )
            scheme = _scheme_or_404(conn, row["scheme_id"], "灰度关联的方案不存在")
            base_binding = (
                row["base_model_name"], row["base_model_version"],
                row["base_param_set_name"], row["base_param_set_version"],
            )
            target_binding = (
                row["target_model_name"], row["target_model_version"],
                row["target_param_set_name"], row["target_param_set_version"],
            )
            current_binding = (
                scheme["model_name"], scheme["model_version"],
                scheme["param_set_name"], scheme["param_set_version"],
            )
            now = now_utc()
            details: dict[str, Any] = {"scheme_id": row["scheme_id"], "previous_status": row["status"]}
            revision_before = int(scheme["revision"])
            if row["status"] == "canary":
                if current_binding != base_binding:
                    raise ApiError(
                        409, "STATE_CONFLICT", "方案当前绑定已变化，不能回滚该灰度",
                        {"current_binding": list(current_binding), "rollout_base": list(base_binding)},
                    )
                details["binding_changed"] = False
            else:
                if current_binding != target_binding:
                    raise ApiError(
                        409, "STATE_CONFLICT", "方案当前绑定已不是该灰度的目标版本，不能自动回滚",
                        {"current_binding": list(current_binding), "rollout_target": list(target_binding)},
                    )
                conn.execute(
                    """UPDATE schemes SET model_name=?,model_version=?,param_set_name=?,param_set_version=?,
                              revision=revision+1 WHERE scheme_id=?""",
                    (*base_binding, row["scheme_id"]),
                )
                _record_scheme_revision(conn, row["scheme_id"], "ROLLOUT_ROLLED_BACK", now)
                details.update({
                    "binding_changed": True, "revision_before": revision_before,
                    "revision_after": revision_before + 1,
                    "restored_binding": list(base_binding),
                })
            conn.execute(
                "UPDATE version_rollouts SET status='rolled_back', ended_at=?, ended_by=?, end_reason=? WHERE rollout_id=?",
                (now, actor.user_id, cleaned_reason, rollout_id),
            )
            audit_id = append_audit(
                conn, actor=actor, action="ROLLOUT_ROLLED_BACK", entity_type="rollout", entity_id=rollout_id,
                from_state=row["status"], to_state="rolled_back", reason=cleaned_reason,
                details=details, request_id=request_id, occurred_at=now,
            )
            updated = _rollout_or_404(conn, rollout_id)
            scheme_after = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (row["scheme_id"],)).fetchone()
            body = {
                **rollout_view(updated), "scheme": scheme_view(scheme_after), "audit_id": audit_id,
                "binding_changed": bool(details["binding_changed"]),
            }
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, {}, now)
            conn.commit()
            return 200, body, {}
        except BaseException:
            conn.rollback()
            raise


def resolve_forecast_versions(
    conn: Any, scheme: Any, forecast_id: str, assigned_at: str
) -> tuple[dict[str, str], dict[str, Any] | None]:
    """按开放灰度确定性分桶，返回新预报应冻结的版本与分配记录。"""

    rollout = conn.execute(
        "SELECT * FROM version_rollouts WHERE scheme_id=? AND status='canary' ORDER BY started_at DESC, rowid DESC LIMIT 1",
        (scheme["scheme_id"],),
    ).fetchone()
    if rollout is None:
        return {
            "model_name": scheme["model_name"], "model_version": scheme["model_version"],
            "param_set_name": scheme["param_set_name"], "param_set_version": scheme["param_set_version"],
        }, None
    digest = hashlib.sha256(f"{rollout['rollout_id']}:{forecast_id}".encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:4], "big") % 100
    cohort: Literal["canary", "control"] = "canary" if bucket < int(rollout["canary_percent"]) else "control"
    prefix = "target" if cohort == "canary" else "base"
    versions = {
        "model_name": rollout[f"{prefix}_model_name"],
        "model_version": rollout[f"{prefix}_model_version"],
        "param_set_name": rollout[f"{prefix}_param_set_name"],
        "param_set_version": rollout[f"{prefix}_param_set_version"],
    }
    assignment = {
        "forecast_id": forecast_id, "rollout_id": rollout["rollout_id"], "cohort": cohort,
        "bucket": bucket, "assigned_at": assigned_at,
    }
    return versions, assignment

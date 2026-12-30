"""口令、会话与可复现的初始账号。所有秘密来自环境变量或随机生成。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from contextlib import closing
from datetime import datetime, timedelta, timezone

from .settings import Settings
from .storage import connect, initialize_app_database
from .timeutil import now_utc

ROLE_ACCOUNTS = (
    ("usr_forecaster_01", "forecaster", "forecaster"),
    ("usr_chief_01", "chief", "chief"),
    ("usr_admin_01", "admin", "admin"),
    ("usr_inspector_01", "inspector", "inspector"),
)


def hash_password(password: str, iterations: int, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(derived).decode("ascii"),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations, salt_text, digest_text = encoded.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        rounds = int(iterations)
        if rounds <= 0:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def new_session_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hash_session_token(raw)


def hash_session_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_session(conn, user_id: str, ttl_minutes: int) -> tuple[str, str]:
    token, token_hash = new_session_token()
    created = datetime.now(timezone.utc)
    expires = created + timedelta(minutes=ttl_minutes)
    conn.execute(
        "INSERT INTO sessions(token_hash,user_id,created_at,expires_at,revoked_at) VALUES(?,?,?,?,NULL)",
        (token_hash, user_id, created.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
         expires.isoformat(timespec="milliseconds").replace("+00:00", "Z")),
    )
    return token, expires.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _register_param_sets(conn) -> None:
    from .config import load_named_param_set
    from .config import PARAM_SETS_DIR
    import json

    for path in sorted(PARAM_SETS_DIR.glob("*.yaml")):
        param_set = load_named_param_set(path.stem)
        yaml_text = path.read_text(encoding="utf-8")
        conn.execute(
            "INSERT OR IGNORE INTO param_sets(name,version,file_name,yaml_sha256,parameters_json,provenance_json,registered_at) VALUES(?,?,?,?,?,?,?)",
            (param_set.name, param_set.version, path.name, param_set.sha256,
             json.dumps(dict(param_set.parameters), ensure_ascii=False, sort_keys=True),
             json.dumps(dict(param_set.provenance), ensure_ascii=False, sort_keys=True), now_utc()),
        )
        # R4：内容副本用于摘要链复核与随内部请求交给模型服务；已登记项保持只读。
        conn.execute(
            "INSERT OR IGNORE INTO param_set_artifacts(name,version,yaml_text,yaml_sha256,source,registered_by,request_id) VALUES(?,?,?,?, 'bootstrap',NULL,NULL)",
            (param_set.name, param_set.version, yaml_text, param_set.sha256),
        )


def _register_model_version(conn) -> None:
    import xaj

    baseline = os.environ.get("QINGHE_MODEL_BASELINE") or "data/golden/baseline.json"
    conn.execute(
        "INSERT OR IGNORE INTO model_versions(name,version,code_sha256,baseline_path,registered_at) VALUES(?,?,?,?,?)",
        ("xaj", xaj.__version__, sha256_bytes(xaj.__file__), baseline, now_utc()),
    )


def sha256_bytes(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def bootstrap_application(settings: Settings) -> None:
    """建表、登记只读参数/模型版本、幂等导入四场、创建初始四角色。"""

    from .storage import import_all_golden, import_qc_samples, validate_qc_rules
    from .warnings import validate_warning_thresholds

    validate_qc_rules()
    validate_warning_thresholds()
    initialize_app_database(settings.app_db_path)
    with closing(connect(settings.app_db_path)) as conn:
        _register_param_sets(conn)
        _register_model_version(conn)
        conn.commit()
    import_all_golden(settings.app_db_path)
    import_qc_samples(settings.app_db_path)
    if not settings.bootstrap_password:
        return
    if len(settings.bootstrap_password) < 8:
        raise ValueError("QINGHE_BOOTSTRAP_PASSWORD 至少需要 8 个字符")
    with closing(connect(settings.app_db_path)) as conn:
        for user_id, username, role in ROLE_ACCOUNTS:
            if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                continue
            conn.execute(
                "INSERT INTO users(user_id,username,password_hash,role,is_active,created_at) VALUES(?,?,?,?,1,?)",
                (user_id, username, hash_password(settings.bootstrap_password, settings.password_iterations), role, now_utc()),
            )
            # 只有显式环境变量指定额外引导账号时才创建，不在日志打印口令。
        conn.commit()

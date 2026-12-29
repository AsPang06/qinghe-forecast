"""R4 参数版本登记的只读校验。

数据库保存启动登记与运行期登记的统一内容副本；每次建方案/发起预报/健康检查
都重算摘要并校验结构、名称、版本和规范化参数，防止登记表与内容不一致。
"""
from __future__ import annotations

from typing import Any

from .config import ConfigError, ParamSet, load_param_set_text
from .timeutil import canonical_json, parse_json


def verify_registered_param_set(conn: Any, name: str, version: str) -> tuple[ParamSet, Any]:
    """返回 (解析后的参数集, param_sets 行)；任何缺失或不一致均抛 ValueError。"""

    row = conn.execute(
        """SELECT p.*, a.yaml_text AS artifact_yaml_text, a.yaml_sha256 AS artifact_yaml_sha256,
                  a.source AS artifact_source, a.registered_by AS artifact_registered_by,
                  a.request_id AS artifact_request_id
           FROM param_sets p LEFT JOIN param_set_artifacts a ON a.name=p.name AND a.version=p.version
           WHERE p.name=? AND p.version=?""",
        (name, version),
    ).fetchone()
    if row is None:
        raise ValueError("parameter version is not registered")
    if row["artifact_yaml_text"] is None or row["artifact_yaml_sha256"] != row["yaml_sha256"]:
        raise ValueError("parameter artifact is missing or checksum differs")
    try:
        param_set = load_param_set_text(
            row["artifact_yaml_text"], source="<registered>", expected_sha256=row["yaml_sha256"]
        )
        if (
            param_set.name != row["name"]
            or param_set.version != row["version"]
            or param_set.sha256 != row["yaml_sha256"]
        ):
            raise ValueError("parameter identity or checksum mismatch")
        if canonical_json(dict(param_set.parameters)) != canonical_json(parse_json(row["parameters_json"])):
            raise ValueError("parameter values differ from registered metadata")
        if canonical_json(dict(param_set.provenance)) != canonical_json(parse_json(row["provenance_json"]) or {}):
            raise ValueError("parameter provenance differs from registered metadata")
    except (ConfigError, TypeError, ValueError) as exc:
        raise ValueError(f"registered parameter cannot be verified: {exc}") from None
    return param_set, row


def artifact_row(conn: Any, name: str, version: str) -> Any:
    return conn.execute(
        "SELECT * FROM param_set_artifacts WHERE name=? AND version=?", (name, version)
    ).fetchone()

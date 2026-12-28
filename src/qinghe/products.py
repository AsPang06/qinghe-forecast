"""值班长审核、不可变签发产品与更正链（业务闭环阶段，C4）。"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

from .errors import ApiError
from .forecasting import (
    _metrics_view, _point_view, _snapshot_ref, _versions_view,
)
from .governance import (
    Actor, append_audit, new_id, payload_hash, read_idempotent, save_idempotent,
    validate_idempotency_key,
)
from .notifications import enqueue_product_notification
from .storage import connect
from .timeutil import canonical_json, now_utc, parse_json


def _normal_opinion(value: str, *, field: str = "opinion") -> str:
    """保留正文换行，只去掉首尾空白；校验与持久化使用同一个值。"""
    value = value.strip()
    if not 2 <= len(value) <= 2000:
        raise ApiError(422, "VALIDATION_ERROR", "意见长度须为 2–2000 个字符且不能为空白", {
            "issues": [{"field": field, "reason": "length_or_blank"}],
        })
    return value


def product_view(row: Any) -> dict[str, Any]:
    return {
        "product_id": row["product_id"],
        "forecast_id": row["forecast_id"],
        "issued_by": row["issued_by"],
        "issued_at": row["issued_at"],
        "opinion": row["opinion"],
        "content_sha256": row["content_sha256"],
        "supersedes_product_id": row["supersedes_product_id"],
        "content": parse_json(row["content_json"]),
        "immutable": True,
    }


def return_forecast(
    db_path: str, actor: Actor, forecast_id: str, opinion: str, key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """退回仅改变签发生命周期；不修改任务、点集、指标或原审计。"""
    idem_key = validate_idempotency_key(key)
    opinion = _normal_opinion(opinion)
    request_sha = payload_hash({"forecast_id": forecast_id, "opinion": opinion})
    scope = f"forecast.return:{forecast_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            forecast = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            if forecast is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
            if forecast["task_status"] != "succeeded" or forecast["publish_status"] != "draft":
                raise ApiError(409, "STATE_CONFLICT", "只有成功的草稿可以退回", {
                    "task_status": forecast["task_status"], "publish_status": forecast["publish_status"],
                })
            now = now_utc()
            audit_id = append_audit(
                conn, actor=actor, action="FORECAST_RETURNED", entity_type="forecast", entity_id=forecast_id,
                from_state="draft", to_state="returned", reason=opinion,
                details={"opinion": opinion, "reviewed_by": actor.user_id},
                request_id=request_id, occurred_at=now,
            )
            changed = conn.execute(
                "UPDATE forecasts SET publish_status='returned' WHERE forecast_id=? AND task_status='succeeded' AND publish_status='draft'",
                (forecast_id,),
            )
            if changed.rowcount != 1:
                raise ApiError(409, "STATE_CONFLICT", "预报状态已改变，请重新读取")
            body = {
                "forecast_id": forecast_id, "publish_status": "returned", "opinion": opinion,
                "reviewed_by": actor.user_id, "reviewed_at": now, "audit_id": audit_id, "request_id": request_id,
            }
            headers: dict[str, str] = {}
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 200, body, headers, now)
            conn.commit()
            return 200, body, headers
        except BaseException:
            conn.rollback()
            raise


def issue_product(
    db_path: str, actor: Actor, forecast_id: str, opinion: str, supersedes_product_id: str | None,
    key: str | None, request_id: str,
) -> tuple[int, dict[str, Any], dict[str, str]]:
    """一次事务冻结内容、签发、更正链唯一性、审计与幂等响应。"""
    idem_key = validate_idempotency_key(key)
    opinion = _normal_opinion(opinion)
    request_sha = payload_hash({
        "forecast_id": forecast_id, "opinion": opinion, "supersedes_product_id": supersedes_product_id,
    })
    scope = f"forecast.issue:{forecast_id}"
    with closing(connect(db_path)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if actor.user_id is not None:
                cached = read_idempotent(conn, actor.user_id, scope, idem_key, request_sha)
                if cached is not None:
                    conn.rollback()
                    return cached
            forecast = conn.execute("SELECT * FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
            if forecast is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
            existing = conn.execute("SELECT product_id FROM products WHERE forecast_id=?", (forecast_id,)).fetchone()
            if existing is not None:
                if supersedes_product_id is not None:
                    target = conn.execute("SELECT forecast_id FROM products WHERE product_id=?", (supersedes_product_id,)).fetchone()
                    if target is not None and target["forecast_id"] == forecast_id:
                        raise ApiError(409, "CORRECTION_TARGET_INVALID", "不能用本条预报更正自身产品", {
                            "reason": "same_forecast", "supersedes_product_id": supersedes_product_id,
                        })
                raise ApiError(409, "PRODUCT_ALREADY_EXISTS", "该预报已签发产品", {"product_id": existing["product_id"]})
            if forecast["task_status"] != "succeeded":
                raise ApiError(409, "STATE_CONFLICT", "只有任务成功的预报可以签发", {
                    "reason": "task_not_succeeded", "task_status": forecast["task_status"],
                })
            if forecast["publish_status"] != "draft":
                raise ApiError(409, "STATE_CONFLICT", "只有未签发草稿可以签发", {
                    "reason": "not_draft", "publish_status": forecast["publish_status"],
                })
            scheme = conn.execute("SELECT * FROM schemes WHERE scheme_id=?", (forecast["scheme_id"],)).fetchone()
            if scheme is None:
                raise ApiError(409, "STATE_CONFLICT", "预报所引用的方案定义不存在", {"reason": "scheme_unavailable"})
            basin_id = scheme["basin_id"]

            # 阻断的是进入本预报冻结输入的已验收批次中的未澄清 P1；
            # 隔离的质控来报不会混入正式输入，也不应与本条预报错误关联。
            open_p1 = conn.execute(
                """SELECT q.alert_id FROM qc_alerts q JOIN data_batches b ON b.batch_id=q.batch_id
                   JOIN forecasts f ON f.forecast_id=?
                   JOIN input_snapshots i ON i.snapshot_id=f.snapshot_id
                   WHERE b.event_id=i.event_id AND b.source_name=('golden/' || i.event_id || '.csv')
                     AND b.status='passed' AND q.status='open' AND q.severity='P1'
                   ORDER BY q.alert_id""",
                (forecast_id,),
            ).fetchall()
            if open_p1:
                raise ApiError(409, "STATE_CONFLICT", "冻结输入存在未澄清的 P1 质控告警", {
                    "reason": "unresolved_p1_alerts", "alert_ids": [row["alert_id"] for row in open_p1],
                })

            if supersedes_product_id is not None:
                target = conn.execute(
                    """SELECT p.*, f.scheme_id AS target_scheme_id, s.basin_id AS target_basin_id
                       FROM products p JOIN forecasts f ON f.forecast_id=p.forecast_id
                       JOIN schemes s ON s.scheme_id=f.scheme_id WHERE p.product_id=?""",
                    (supersedes_product_id,),
                ).fetchone()
                if target is None:
                    raise ApiError(404, "RESOURCE_NOT_FOUND", "被更正的产品不存在或尚未签发")
                if target["target_basin_id"] != basin_id:
                    raise ApiError(409, "CORRECTION_TARGET_INVALID", "更正目标与本预报不属于同一流域", {
                        "reason": "basin_mismatch", "supersedes_product_id": supersedes_product_id,
                    })
                if target["forecast_id"] == forecast_id:
                    raise ApiError(409, "CORRECTION_TARGET_INVALID", "不能用本条预报更正自身产品", {
                        "reason": "same_forecast", "supersedes_product_id": supersedes_product_id,
                    })
                successor = conn.execute(
                    "SELECT product_id FROM products WHERE supersedes_product_id=?", (supersedes_product_id,),
                ).fetchone()
                if successor is not None:
                    raise ApiError(409, "PRODUCT_ALREADY_SUPERSEDED", "被更正产品已有后继产品，请指向当前链尾", {
                        "supersedes_product_id": supersedes_product_id, "current_product_id": successor["product_id"],
                    })

            snapshot = conn.execute("SELECT * FROM input_snapshots WHERE snapshot_id=?", (forecast["snapshot_id"],)).fetchone()
            metric_row = conn.execute("SELECT * FROM forecast_metrics WHERE forecast_id=?", (forecast_id,)).fetchone()
            point_rows = conn.execute(
                "SELECT * FROM forecast_points WHERE forecast_id=? ORDER BY period_index", (forecast_id,),
            ).fetchall()
            if snapshot is None or metric_row is None or not point_rows:
                raise ApiError(409, "STATE_CONFLICT", "预报结果或冻结输入不完整，不能签发", {"reason": "results_incomplete"})

            now = now_utc()
            product_id = new_id("prd_", 16)
            content = {
                "basin_id": basin_id,
                "scheme_id": forecast["scheme_id"],
                "scheme_revision": int(forecast["scheme_revision"]),
                "forecast_kind": forecast["forecast_kind"],
                "versions": _versions_view(forecast),
                "snapshot": _snapshot_ref(snapshot),
                "points": [_point_view(row) for row in point_rows],
                "metrics": _metrics_view(metric_row),
                "issued_by": actor.user_id,
                "issued_at": now,
                "opinion": opinion,
                "supersedes_product_id": supersedes_product_id,
            }
            content_json = canonical_json(content)
            content_sha256 = payload_hash(content)
            action = "PRODUCT_CORRECTION_ISSUED" if supersedes_product_id is not None else "PRODUCT_ISSUED"
            audit_id = append_audit(
                conn, actor=actor, action=action, entity_type="product", entity_id=product_id,
                from_state="draft", to_state="issued", reason=opinion,
                details={
                    "forecast_id": forecast_id, "product_id": product_id, "content_sha256": content_sha256,
                    "supersedes_product_id": supersedes_product_id,
                    "superseded_forecast_id": target["forecast_id"] if supersedes_product_id is not None else None,
                },
                request_id=request_id, occurred_at=now,
            )
            conn.execute(
                """INSERT INTO products(product_id,forecast_id,content_json,content_sha256,issued_by,issued_at,
                       opinion,supersedes_product_id,audit_id)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (product_id, forecast_id, content_json, content_sha256, actor.user_id, now, opinion,
                 supersedes_product_id, audit_id),
            )
            changed = conn.execute(
                "UPDATE forecasts SET publish_status='issued' WHERE forecast_id=? AND task_status='succeeded' AND publish_status='draft'",
                (forecast_id,),
            )
            if changed.rowcount != 1:
                raise ApiError(409, "STATE_CONFLICT", "预报状态已改变，请重新读取")
            row = conn.execute("SELECT * FROM products WHERE product_id=?", (product_id,)).fetchone()
            body = product_view(row)
            headers = {"Location": f"/api/v1/products/{product_id}"}
            # 同事务入箱：产品已签发但通知丢失的中间状态不可提交。
            enqueue_product_notification(conn, body, now)
            save_idempotent(conn, actor.user_id, scope, idem_key, request_sha, 201, body, headers, now)
            conn.commit()
            return 201, body, headers
        except (sqlite3.IntegrityError, sqlite3.OperationalError) as exc:
            conn.rollback()
            # 两个连接并发指向同一链尾时，数据库部分唯一索引拒绝后到者；重新读取
            # 已提交的链尾给出稳定业务错误。数据库忙等瞬态错误仍按原样上抛。
            if "constraints failed" in str(exc).lower() and supersedes_product_id is not None:
                with closing(connect(db_path)) as reader:
                    successor = reader.execute(
                        "SELECT product_id FROM products WHERE supersedes_product_id=?", (supersedes_product_id,),
                    ).fetchone()
                if successor is not None:
                    raise ApiError(409, "PRODUCT_ALREADY_SUPERSEDED", "被更正产品已有后继产品，请指向当前链尾", {
                        "supersedes_product_id": supersedes_product_id, "current_product_id": successor["product_id"],
                    }) from None
                raise ApiError(409, "CORRECTION_TARGET_INVALID", "更正目标不满足链尾约束", {
                    "reason": "constraint_conflict", "supersedes_product_id": supersedes_product_id,
                }) from None
            raise
        except BaseException:
            conn.rollback()
            raise


def get_product(db_path: str, product_id: str) -> dict[str, Any]:
    with closing(connect(db_path)) as conn:
        row = conn.execute("SELECT * FROM products WHERE product_id=?", (product_id,)).fetchone()
    if row is None:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的产品不存在")
    return product_view(row)


def get_forecast_product(db_path: str, forecast_id: str) -> dict[str, Any]:
    with closing(connect(db_path)) as conn:
        forecast = conn.execute("SELECT 1 FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        if forecast is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "请求的预报不存在")
        row = conn.execute("SELECT * FROM products WHERE forecast_id=?", (forecast_id,)).fetchone()
    if row is None:
        raise ApiError(409, "PRODUCT_NOT_ISSUED", "该预报尚未签发正式产品")
    return product_view(row)

#!/usr/bin/env python3
"""轻量结构检查 + 权限边界检查；不替代正式的 OpenAPI 3.1 校验器。

用法：python tools/validate_contract.py [openapi.yaml]
仅依赖 PyYAML。退出码 0 表示全部结构断言成立；非 0 时逐条打印失败原因。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "openapi.yaml"
ALL = ["forecaster", "chief", "admin", "inspector"]
EXPECTED_ROLES = {
    "getHealth": [],
    "login": [],
    "getCurrentUser": ALL,
    "logout": ALL,
    "listEvents": ALL,
    "getStationSeries": ALL,
    "listParamSets": ["admin"],
    "getParamSet": ["admin"],
    "listSchemes": ALL,
    "createScheme": ["admin"],
    "getScheme": ALL,
    "deleteScheme": ["admin"],
    "getSchemeSchedule": ALL,
    "registerParamSet": ["admin"],
    "listSchemeRollouts": ALL,
    "startRollout": ["admin"],
    "listRollouts": ALL,
    "getRollout": ALL,
    "changeRolloutCanary": ["admin"],
    "promoteRollout": ["admin"],
    "rollbackRollout": ["admin"],
    "activateScheme": ["admin"],
    "deactivateScheme": ["admin"],
    "rollbackScheme": ["admin"],
    "listForecasts": ALL,
    "createForecast": ["forecaster"],
    "getForecast": ALL,
    "adjustForecastInitialState": ["chief"],
    "getForecastExport": ALL,
    "compareForecasts": ALL,
    "getForecastErrorAnalysis": ALL,
    "replayForecast": ["forecaster"],
    "returnForecast": ["chief"],
    "issueProduct": ["chief"],
    "getForecastProduct": ALL,
    "getProduct": ALL,
    "listQcAlerts": ["inspector", "admin"],
    "acknowledgeQcAlert": ["inspector"],
    "listWarnings": ALL,
    "acknowledgeWarning": ["inspector"],
    "listAuditLogs": ["admin"],
    "getDailyMonitoring": ["inspector", "admin"],
    "submitModelRun": None,
    "getModelJob": None,
}
HTTP = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def operations(doc: dict[str, Any]):
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if method.lower() in HTTP:
                yield path, method.upper(), op


def resolve(doc: dict[str, Any], ref: str) -> Any:
    if not ref.startswith("#/"):
        raise AssertionError(f"仅允许本地 $ref，发现 {ref}")
    cur: Any = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(cur, dict) or part not in cur:
            raise AssertionError(f"无法解析 $ref {ref}")
        cur = cur[part]
    return cur


def walk_refs(value: Any, found: list[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "$ref" and isinstance(v, str):
                found.append(v)
            else:
                walk_refs(v, found)
    elif isinstance(value, list):
        for v in value:
            walk_refs(v, found)


def check(doc: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    def ok(cond: bool, msg: str) -> None:
        if not cond:
            errors.append(msg)

    ok(doc.get("openapi") == "3.1.0", "openapi 必须为 3.1.0")
    version = doc.get("info", {}).get("version")
    ok(version == "0.2.0", "info.version 必须为 0.2.0")
    health_schema = doc.get("components", {}).get("schemas", {}).get("Health", {})
    health_version = health_schema.get("properties", {}).get("contract_version", {})
    ok(health_version.get("const") == version, "Health.contract_version.const 必须与 info.version 一致")
    health_ok = (
        doc.get("paths", {}).get("/health", {}).get("get", {}).get("responses", {})
        .get("200", {}).get("content", {}).get("application/json", {})
        .get("examples", {}).get("ok", {}).get("value", {})
    )
    ok(health_ok.get("contract_version") == version, "/health 的 ok 示例 contract_version 必须与 info.version 一致")
    servers = [s.get("url") for s in doc.get("servers", [])]
    ok(servers == ["http://app:8000"], "顶层 servers 仅应指向应用服务 http://app:8000")
    schemes = doc.get("components", {}).get("securitySchemes", {})
    ok(schemes.get("bearerAuth", {}).get("scheme") == "bearer", "缺少 bearerAuth")
    ok(schemes.get("internalToken", {}).get("name") == "X-Internal-Token", "缺少内部令牌认证")
    ok(set(doc.get("components", {}).get("schemas", {})) >= {"ErrorEnvelope", "ForecastDetail", "Product", "ModelRunRequest"}, "缺少关键 schema")

    refs: list[str] = []
    walk_refs(doc, refs)
    for ref in sorted(set(refs)):
        try:
            resolve(doc, ref)
        except AssertionError as exc:
            errors.append(str(exc))

    seen_ids: set[str] = set()
    actual_roles: dict[str, Any] = {}
    app_writes: list[str] = []
    for path, method, op in operations(doc):
        oid = op.get("operationId")
        ok(bool(oid), f"{method} {path} 缺少 operationId")
        ok(oid not in seen_ids, f"operationId 重复: {oid}")
        seen_ids.add(oid)
        ok(bool(op.get("summary")), f"{oid} 缺少 summary")
        ok(bool(op.get("tags")), f"{oid} 缺少 tags")
        ok(bool(op.get("responses")), f"{oid} 缺少 responses")
        ok(any(str(code).startswith("2") for code in op.get("responses", {})), f"{oid} 没有 2xx 响应")
        if oid == "login":
            ok(op.get("security") == [], "login 必须显式 security: []")
            ok("401" in op.get("responses", {}), "login 必须定义 401")
            actual_roles[oid] = []
        elif oid == "getHealth":
            ok(op.get("security") == [], "health 必须公开")
            actual_roles[oid] = []
        elif path.startswith("/api/v1/models/"):
            ok(op.get("security") == [{"internalToken": []}], f"{oid} 必须使用 internalToken")
            ok(op.get("servers") == [{"url": "http://model:8001", "description": "独立模型服务（仅在内部网络可达）"}], f"{oid} 必须覆盖 servers 到模型服务")
            actual_roles[oid] = None
            ok("x-required-roles" not in op, f"{oid} 不应有最终用户角色")
        else:
            ok("bearerAuth" in doc.get("components", {}).get("securitySchemes", {}), "缺少 bearerAuth")
            roles = op.get("x-required-roles")
            ok(isinstance(roles, list) and all(r in ALL for r in roles), f"{oid} 的 x-required-roles 非法")
            actual_roles[oid] = roles
            if method in {"POST", "DELETE"}:
                app_writes.append(oid)
                if oid not in {"login", "logout"}:
                    params = op.get("parameters", [])
                    names = []
                    for param in params:
                        if "$ref" in param:
                            param = resolve(doc, param["$ref"])
                        names.append(param.get("name"))
                    ok("Idempotency-Key" in names, f"{oid} 是业务写操作但没有 Idempotency-Key")
            if oid not in {"login", "getHealth"}:
                ok("401" in op.get("responses", {}), f"{oid} 缺少 401")
                if roles and roles != ALL:
                    ok("403" in op.get("responses", {}), f"{oid} 有角色限制但没有 403")
        # 所有路径参数都要被显式声明且 required
        template_vars = set(re.findall(r"\{([^}]+)\}", path))
        declared = set()
        for param in op.get("parameters", []):
            if "$ref" in param:
                param = resolve(doc, param["$ref"])
            if param.get("in") == "path":
                declared.add(param.get("name"))
                ok(param.get("required") is True, f"{oid} 路径参数 {param.get('name')} 必须 required")
        ok(template_vars == declared, f"{oid} 路径参数声明不匹配: template={template_vars} declared={declared}")
    missing = sorted(set(EXPECTED_ROLES) - set(actual_roles))
    extra = sorted(set(actual_roles) - set(EXPECTED_ROLES))
    ok(not missing and not extra, f"operationId 集合与权限矩阵不一致: missing={missing} extra={extra}")
    for oid, expected in EXPECTED_ROLES.items():
        if oid in actual_roles:
            ok(actual_roles[oid] == expected, f"{oid} 允许角色应为 {expected}，实际 {actual_roles[oid]}")

    # 关键边界：非 chief 绝不能出现在签发/退回上；模型请求不能携带原始参数键值。
    for oid in ("issueProduct", "returnForecast"):
        ok(actual_roles.get(oid) == ["chief"], f"{oid} 仅 chief")
        ok("admin" not in (actual_roles.get(oid) or []), f"admin 不得出现在 {oid}")
    ok(all(actual_roles.get(x) == ["forecaster"] for x in ("createForecast", "replayForecast")), "预报/回放仅 forecaster")
    ok(actual_roles.get("acknowledgeQcAlert") == ["inspector"], "告警确认仅 inspector")
    ok(actual_roles.get("listWarnings") == ALL, "超警预警所有已认证角色可读")
    ok(actual_roles.get("acknowledgeWarning") == ["inspector"], "超警预警确认仅 inspector")
    ok(actual_roles.get("listAuditLogs") == ["admin"], "审计仅 admin")
    # R4：运行期参数集登记与灰度发布只能由管理员操作，读接口四角色均可，且模型参数边界只允许登记版本 YAML。
    for oid in ("registerParamSet", "startRollout", "changeRolloutCanary", "promoteRollout", "rollbackRollout"):
        ok(actual_roles.get(oid) == ["admin"], f"{oid} 仅 admin")
    for oid in ("listSchemeRollouts", "listRollouts", "getRollout"):
        ok(actual_roles.get(oid) == ALL, f"{oid} 所有已认证角色可读")
    schemas = doc["components"]["schemas"]
    for name in ("FloodWarning", "FloodWarningList", "FloodWarningStatus", "AcknowledgeWarningRequest"):
        ok(name in schemas, f"缺少 O2 schema {name}")
    ok(schemas["FloodWarning"].get("additionalProperties") is False, "FloodWarning 必须封闭")
    ok("FLOOD_WARNING_ACKNOWLEDGED" in schemas["AuditAction"]["enum"], "超警预警确认必须进入审计动作")
    run_req = schemas["ModelRunRequest"]
    ok(run_req.get("additionalProperties") is False, "ModelRunRequest 必须禁止额外字段")
    ok(set(run_req.get("properties", {})) == {"request_id", "basin", "params", "input"}, "模型请求形状改变")
    ref = schemas["ModelParameterRef"]
    ok(
        set(ref.get("properties", {})) == {"model", "model_version", "param_set", "param_set_version", "param_set_sha256", "param_set_yaml"},
        "模型参数引用只能包含版本引用，以及灰度可选的已登记 YAML 全文与哈希",
    )
    ok(ref.get("additionalProperties") is False, "ModelParameterRef 必须禁止额外字段，防止参数真值透传")
    ok(not set(ref.get("properties", {})) & set(schemas["Parameters16"]["properties"]), "模型请求泄漏了原始参数")
    ok("param_set_sha256" in ref.get("properties", {}) and "param_set_yaml" in ref.get("properties", {}), "灰度 YAML 引用必须同时声明哈希与 YAML 全文")
    ok(set(schemas["Parameters16"]["properties"]) == {"K", "WUM", "WLM", "WDM", "C", "B", "IM", "SM", "EX", "KI", "KG", "CS", "CI", "CG", "KE", "X"}, "应为 16 个一期参数")
    ok(schemas["ForecastDetail"].get("additionalProperties") is False and "allOf" not in schemas["ForecastDetail"], "ForecastDetail 应显式枚举字段，不能 allOf 叠 additionalProperties:false")
    for name in ("Product", "ForecastMetrics", "InputSnapshotRef", "FrozenVersions", "AuditLog"):
        ok(name in schemas, f"缺少 {name}")
    # 状态/错误关键契约
    ok(set(schemas["TaskStatus"]["enum"]) == {"queued", "running", "succeeded", "failed"}, "任务状态枚举")
    ok(set(schemas["PublishStatus"]["enum"]) == {"draft", "returned", "issued"}, "发布状态枚举")
    ok(set(schemas["Role"]["enum"]) == set(ALL), "角色枚举")
    ok(set(schemas["AuditAction"]["enum"]) >= {"PRODUCT_ISSUED", "PRODUCT_CORRECTION_ISSUED", "FORECAST_RETURNED", "SCHEME_ROLLED_BACK", "SCHEME_DELETED", "QC_ALERT_ACKNOWLEDGED"}, "审计动作覆盖不足（含更正签发与方案删除）")
    ok(
        set(schemas["AuditAction"]["enum"]) >= {"PARAM_SET_REGISTERED", "ROLLOUT_STARTED", "ROLLOUT_PERCENT_CHANGED", "ROLLOUT_PROMOTED", "ROLLOUT_ROLLED_BACK"},
        "R4 参数集登记与灰度动作必须进入审计枚举",
    )
    for name in ("ParamSetRegisterRequest", "RolloutStartRequest", "RolloutCanaryRequest", "RolloutReasonRequest", "Rollout", "RolloutList", "RolloutBinding", "RolloutAssignment"):
        ok(name in schemas, f"缺少 R4 schema {name}")
    ok("source" in schemas["ParamSet"].get("properties", {}) and "registered_by" in schemas["ParamSet"].get("properties", {}), "ParamSet 必须回注登记来源与登记人")
    ok(schemas["Rollout"].get("additionalProperties") is False, "Rollout 必须封闭")
    ok("rollout" in schemas["ForecastDetail"].get("properties", {}), "ForecastDetail 必须回注任务灰度分配")
    registration = schemas["ParamSetRegistration"]
    ok(registration.get("additionalProperties") is False and {"parameters", "audit_id", "request_id"} <= set(registration.get("required", [])), "参数集登记响应必须封闭并含参数、审计与请求号")
    assignment = schemas["RolloutAssignment"]
    ok(set(assignment.get("required", [])) == {"forecast_id", "rollout_id", "cohort", "bucket", "assigned_at"}, "灰度任务分配字段不符")
    ok(set(assignment["properties"]["cohort"]["enum"]) == {"canary", "control"}, "灰度队列只能是 canary/control")
    for oid in ("startRollout", "changeRolloutCanary", "promoteRollout", "rollbackRollout"):
        op = next(op for _p, _m, op in operations(doc) if op.get("operationId") == oid)
        ok("Idempotency-Key" in [resolve(doc, p["$ref"]).get("name") if "$ref" in p else p.get("name") for p in op.get("parameters", [])], f"{oid} 缺少 Idempotency-Key")
    # v0.2.0：定时调度回注 + queued 预报初态校正。新写接口只允许 chief；管理员/预报员不能越权。
    ok(set(schemas["ScheduleMode"]["enum"]) == {"manual", "daily", "flood_season"}, "调度模式仅 manual/daily/flood_season")
    create_scheme = schemas["SchemeCreateRequest"]
    ok("schedule" in create_scheme.get("properties", {}) and "schedule" not in create_scheme.get("required", []), "scheme.schedule 为可选输入并由模式语义约束")
    ok(schemas["ScheduleConfig"].get("additionalProperties") is False, "ScheduleConfig 必须封闭")
    ok(set(schemas["InitialStateRequest"].get("required", [])) == {"state0", "reason"}, "初态校正必须同时提交完整 state0 与 reason")
    ok(schemas["InitialStateRequest"].get("additionalProperties") is False and schemas["InitialStateAdjustmentResponse"].get("additionalProperties") is False, "初态校正输入输出必须封闭")
    ok(actual_roles.get("adjustForecastInitialState") == ["chief"], "初态校正仅 chief")
    ok(actual_roles.get("getSchemeSchedule") == ALL, "调度视图所有已认证角色可读")
    ok("FORECAST_INITIAL_STATE_ADJUSTED" in schemas["AuditAction"]["enum"], "初态校正必须进入审计动作")
    detail_required = set(schemas["ForecastDetail"].get("required", []))
    ok({"initial_state", "initial_state_adjustments", "schedule"} <= detail_required, "ForecastDetail 必须回注初态、校正记录与调度来源")
    adjust_op = doc["paths"]["/api/v1/forecasts/{forecast_id}/initial-state"]["post"]
    ok(adjust_op["requestBody"]["content"]["application/json"]["schema"].get("$ref") == "#/components/schemas/InitialStateRequest", "初态校正入参 schema 引用不符")
    schedule_op = doc["paths"]["/api/v1/schemes/{scheme_id}/schedule"]["get"]
    ok(schedule_op["responses"]["200"]["content"]["application/json"]["schema"].get("$ref") == "#/components/schemas/SchemeSchedule", "调度视图 schema 引用不符")
    # 更正的输入/输出/审计必须同时可见；只读响应里声明 supersedes_product_id 不等于可提交。
    issue = doc["paths"]["/api/v1/forecasts/{forecast_id}/issue"]["post"]
    issue_body = issue["requestBody"]["content"]["application/json"]["schema"]
    ok(issue_body.get("$ref") == "#/components/schemas/IssueProductRequest", "签发入参必须引用 IssueProductRequest（ReviewRequest 仅用于退回）")
    review = schemas["ReviewRequest"]
    ok(review.get("additionalProperties") is False and set(review.get("properties", {})) == {"opinion"}, "ReviewRequest 仅允许退回意见，不得夹带更正引用")
    product_issue = schemas["IssueProductRequest"]
    ok(product_issue.get("type") == "object" and product_issue.get("additionalProperties") is False, "IssueProductRequest 必须为封闭对象")
    ok(product_issue.get("required") == ["opinion"], "IssueProductRequest 仅 opinion 必填，首次签发可省略更正引用")
    ok(set(product_issue.get("properties", {})) == {"opinion", "supersedes_product_id"}, "IssueProductRequest 字段集合不符")
    opinion = product_issue["properties"]["opinion"]
    ok(opinion.get("type") == "string" and opinion.get("minLength") == 2 and opinion.get("maxLength") == 2000, "签发/更正意见长度约束不符")
    supersedes_in = product_issue["properties"]["supersedes_product_id"]
    ok(supersedes_in.get("type") == "string" and supersedes_in.get("minLength") == 1, "更正引用输入必须为非空字符串；首次签发应省略而非传 null")
    product = schemas["Product"]
    content = schemas["ProductContent"]
    ok("supersedes_product_id" in product.get("required", []), "Product 响应必须始终声明 supersedes_product_id")
    ok("supersedes_product_id" in content.get("required", []), "冻结 content 必须包含更正链引用，才能被内容哈希覆盖")
    for owner, name in ((product, "Product"), (content, "ProductContent")):
        prop = owner["properties"]["supersedes_product_id"]
        ok(prop.get("type") == ["string", "null"], f"{name}.supersedes_product_id 必须为 string|null（首次签发为 null）")
    ok(doc["paths"]["/api/v1/forecasts/{forecast_id}/product"]["get"]["responses"]["409"]["content"]["application/json"]["examples"]["notIssued"]["value"]["error"]["code"] == "PRODUCT_NOT_ISSUED", "未签发产品必须 409 PRODUCT_NOT_ISSUED")
    issue_409 = issue["responses"]["409"]["content"]["application/json"]["examples"]
    ok(issue_409["alreadyIssued"]["value"]["error"]["code"] == "PRODUCT_ALREADY_EXISTS", "重复签发必须 409 PRODUCT_ALREADY_EXISTS")
    ok(issue_409["alreadySuperseded"]["value"]["error"]["code"] == "PRODUCT_ALREADY_SUPERSEDED", "更正目标已替代必须 409 PRODUCT_ALREADY_SUPERSEDED")
    ok(issue_409["correctionTargetInvalid"]["value"]["error"]["code"] == "CORRECTION_TARGET_INVALID", "更正目标范围不符必须 409 CORRECTION_TARGET_INVALID")
    ok(issue_409["idempotencyReuse"]["value"]["error"]["code"] == "IDEMPOTENCY_KEY_REUSED", "同键异载荷必须 409 IDEMPOTENCY_KEY_REUSED")
    ok("404" in issue["responses"] and "supersedes_product_id" in " ".join(issue_409["alreadySuperseded"]["value"]["error"]["details"]), "更正拒错的 404 与链尾信息缺失")
    issue_403 = doc["paths"]["/api/v1/forecasts/{forecast_id}/issue"]["post"]["responses"]["403"]
    if "$ref" in issue_403:
        issue_403 = resolve(doc, issue_403["$ref"])
    ok(issue_403["content"]["application/json"]["examples"]["notAllowed"]["value"]["error"]["code"] == "ROLE_NOT_ALLOWED", "越权必须 403 ROLE_NOT_ALLOWED")

    print(f"operations={len(actual_roles)} app_writes={len(app_writes)} schemas={len(schemas)} refs={len(refs)}")
    print("roles=" + ", ".join(f"{k}:{'/'.join(v or [])}" for k, v in actual_roles.items()))
    return errors


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    with path.open("r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    errors = check(doc)
    if errors:
        print(f"FAILED ({len(errors)})")
        for e in errors:
            print(" - " + e)
        return 1
    print("OK: lightweight contract structure + RBAC + trust-boundary checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

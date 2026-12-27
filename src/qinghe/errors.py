"""统一、脱敏的 API 错误信封与请求关联 ID。"""

from __future__ import annotations

import logging
import secrets
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("qinghe.api")


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers or {}


def _rid(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if not rid:
        rid = "req_" + secrets.token_hex(12)
        request.state.request_id = rid
    return rid


def _error(request: Request, status: int, code: str, message: str, details: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> JSONResponse:
    rid = _rid(request)
    error: dict[str, Any] = {"code": code, "message": message, "request_id": rid}
    if details:
        error["details"] = details
    response_headers = {"X-Request-ID": rid}
    response_headers.update(headers or {})
    return JSONResponse(status_code=status, content={"error": error}, headers=response_headers)


def validation_issues(exc: RequestValidationError) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for error in exc.errors():
        location = list(error.get("loc", ()))
        if location and location[0] in {"body", "query", "path", "header", "cookie"}:
            location = location[1:]
        field = ".".join(str(part) for part in location) or "body"
        issues.append({"field": field, "reason": str(error.get("type", "invalid"))})
    return issues


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return _error(request, exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        issues = validation_issues(exc)
        if any(issue["reason"] == "json_invalid" for issue in issues):
            return _error(request, 400, "INVALID_REQUEST", "请求体不是合法 JSON")
        return _error(request, 422, "VALIDATION_ERROR", "请求字段校验失败", {"issues": issues})

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return _error(request, 404, "RESOURCE_NOT_FOUND", "请求的资源不存在")
        if exc.status_code == 405:
            return _error(request, 405, "METHOD_NOT_ALLOWED", "请求方法不受支持")
        return _error(request, int(exc.status_code), "HTTP_ERROR", "请求无法处理")

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error request_id=%s", _rid(request))
        return _error(request, 500, "INTERNAL_ERROR", "服务内部错误，请稍后重试")

"""统一响应包络与 request_id 中间件（docs/18 §18.4）。"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

REQUEST_ID_HEADER = "X-Request-Id"
WORKSPACE_HEADER = "X-Workspace-Id"


def ok(data: Any, request_id: str = "") -> dict[str, Any]:
    return {"code": 0, "message": "success", "data": data, "request_id": request_id}


def fail(code: int, message: str, request_id: str = "", detail: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"code": code, "message": message, "detail": detail or {}, "request_id": request_id}


def current_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "") or ""


def install_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def _request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        rid = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        request.state.request_id = rid
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = rid
        return response


def install_error_handlers(app: FastAPI) -> None:
    from .errors import AppError

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content=fail(exc.code, exc.message, current_request_id(request), exc.detail),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        from .errors import INTERNAL_ERROR

        return JSONResponse(
            status_code=500,
            content=fail(INTERNAL_ERROR, "内部错误", current_request_id(request), {"type": type(exc).__name__}),
        )

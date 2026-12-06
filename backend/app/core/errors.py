"""统一错误码与异常。

错误码段位见 docs/18 §18.4：1xxxx 通用、2xxxx 核心域、3xxxx Dashboard、
4xxxx 任务、5xxxx 风险、6xxxx 协同、7xxxx 记忆、8xxxx Plane、9xxxx 模型。
"""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(
        self,
        code: int,
        message: str,
        *,
        http_status: int = 400,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.detail = detail or {}


# ---- 1xxxx 通用 ----
VALIDATION_FAILED = 10001
UNAUTHENTICATED = 10002
FORBIDDEN = 10003
NOT_FOUND = 10004
IDEMPOTENCY_CONFLICT = 10005
RATE_LIMITED = 10006
INSUFFICIENT_DATA = 10007
DEPENDENCY_UNAVAILABLE = 10008
INTERNAL_ERROR = 10009
INVALID_STATE = 10010
WORKSPACE_REQUIRED = 10011
PAYLOAD_TOO_LARGE = 10012


def validation(message: str = "参数校验失败", **detail: Any) -> AppError:
    return AppError(VALIDATION_FAILED, message, http_status=422, detail=detail)


def not_found(message: str = "资源不存在") -> AppError:
    return AppError(NOT_FOUND, message, http_status=404)


def invalid_state(message: str, **detail: Any) -> AppError:
    return AppError(INVALID_STATE, message, http_status=409, detail=detail)


def idempotency_conflict(message: str = "幂等冲突：同一 Idempotency-Key 的载荷不一致") -> AppError:
    return AppError(IDEMPOTENCY_CONFLICT, message, http_status=409)


def insufficient_data(message: str, missing: list[str], **detail: Any) -> AppError:
    return AppError(
        INSUFFICIENT_DATA,
        message,
        http_status=422,
        detail={"missing": missing, **detail},
    )


def dependency_unavailable(component: str, message: str = "外部依赖不可用") -> AppError:
    return AppError(DEPENDENCY_UNAVAILABLE, message, http_status=503, detail={"component": component})

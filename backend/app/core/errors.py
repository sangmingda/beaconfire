"""统一错误码与异常。

错误码段位见 docs/18 §18.4：1xxxx 通用、2xxxx 核心域、3xxxx Dashboard、
4xxxx 任务、5xxxx 风险、6xxxx 协同、7xxxx 记忆、8xxxx Plane、9xxxx 模型。
"""
from __future__ import annotations

from datetime import datetime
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


# ---- 4xxxx 任务引擎（docs/21 §21.7）----
DRAFT_EXPIRED = 40001
DRAFT_OR_TASK_NOT_FOUND = 40002
EFFORT_INVALID = 40003
PRODUCTIVITY_INVALID = 40004
DRAFT_TRANSITION_ILLEGAL = 40005
DRAFT_NOT_EDITABLE = 40006
DRAFT_ALREADY_CONFIRMED = 40007
PLANE_SYNC_FAILED = 40008
RAW_TEXT_INVALID = 40009
PRIORITY_WEIGHTS_INVALID = 40010
SUBTASK_SET_INVALID = 40011
FIELD_PERMISSION_DENIED = 40012
OWNER_NOT_IN_WORKSPACE = 40013
TASK_NOT_FOUND = 40014

TASK_ERROR_CODES = frozenset(range(40001, 40015))


def draft_expired(expired_at: Any) -> AppError:
    # detail 会被信封层直接 json 序列化，datetime 必须先转 ISO 字符串，
    # 否则抛错路径反而变成 500 TypeError（docs/21 §21.7 的 40001 必须稳定返回）。
    if isinstance(expired_at, datetime):
        expired_at = expired_at.isoformat()
    return AppError(
        DRAFT_EXPIRED,
        "任务草案已过期，请重新生成",
        http_status=404,
        detail={"expired_at": expired_at},
    )


def draft_or_task_not_found(message: str = "任务草案或任务不存在") -> AppError:
    # 跨 Workspace 与不存在同码同文案，避免泄露存在性（UT-M04-023）。
    return AppError(DRAFT_OR_TASK_NOT_FOUND, message, http_status=404)


def task_not_found(task_id: str) -> AppError:
    return AppError(TASK_NOT_FOUND, f"任务 {task_id} 不存在", http_status=404, detail={"task_id": task_id})


def effort_invalid(message: str, **detail: Any) -> AppError:
    return AppError(EFFORT_INVALID, message, http_status=422, detail=detail)


def productivity_invalid(message: str = "效能数据不可用，无法估算工期", **detail: Any) -> AppError:
    return AppError(PRODUCTIVITY_INVALID, message, http_status=422, detail=detail)


def draft_transition_illegal(message: str, current: str, **detail: Any) -> AppError:
    return AppError(
        DRAFT_TRANSITION_ILLEGAL,
        message,
        http_status=409,
        detail={"current_status": current, **detail},
    )


def draft_not_editable(current: str) -> AppError:
    return AppError(
        DRAFT_NOT_EDITABLE,
        "草案已确认，不能再修改",
        http_status=409,
        detail={"current_status": current},
    )


def draft_already_confirmed(current: str, idempotency_key: str) -> AppError:
    return AppError(
        DRAFT_ALREADY_CONFIRMED,
        "草案已确认，换一个 Idempotency-Key 不会重复确认",
        http_status=409,
        detail={"current_status": current, "idempotency_key": idempotency_key},
    )


def plane_sync_failed(message: str, **detail: Any) -> AppError:
    return AppError(
        PLANE_SYNC_FAILED,
        message,
        http_status=503,
        detail={"component": "plane", **detail},
    )


def raw_text_invalid(message: str = "raw_text 需为 3—2000 字", **detail: Any) -> AppError:
    return AppError(RAW_TEXT_INVALID, message, http_status=422, detail=detail)


def priority_weights_invalid(message: str, **detail: Any) -> AppError:
    return AppError(PRIORITY_WEIGHTS_INVALID, message, http_status=500, detail=detail)


def subtask_set_invalid(message: str, **detail: Any) -> AppError:
    return AppError(SUBTASK_SET_INVALID, message, http_status=422, detail=detail)


def field_permission_denied(field: str) -> AppError:
    return AppError(
        FIELD_PERMISSION_DENIED,
        f"字段 {field} 不允许在草案阶段修改",
        http_status=403,
        detail={"field": field},
    )


def owner_not_in_workspace(user_id: Any) -> AppError:
    return AppError(
        OWNER_NOT_IN_WORKSPACE,
        "指定的负责人不是当前 Workspace 成员",
        http_status=422,
        detail={"user_id": str(user_id)},
    )


# ---- 6xxxx 协同空间（docs/23 §23.7）----
MEETING_NOT_FOUND = 60001
UPLOAD_TYPE_UNSUPPORTED = 60002
STORAGE_UNAVAILABLE = 60003
UPLOAD_TOO_LARGE = 60004
MINUTES_MISSING = 60005
MINUTES_REVISION_STALE = 60006
CONFIRM_DUPLICATED = 60008
CONFIRM_DRAFT_MISSING = 60009
QUERY_INVALID = 60011

COLLAB_ERROR_CODES = frozenset({60001, 60002, 60003, 60004, 60005, 60006, 60008, 60009, 60011})


def meeting_not_found(meeting_id: Any = None) -> AppError:
    # 不存在与跨 Workspace 同码同文案，避免探测（UT-M06-012）。
    return AppError(
        MEETING_NOT_FOUND,
        "会议不存在或不属于当前 Workspace",
        http_status=404,
        detail={} if meeting_id is None else {"meeting_id": str(meeting_id)},
    )


def upload_type_unsupported(content_type: str, allowed: list[str]) -> AppError:
    return AppError(
        UPLOAD_TYPE_UNSUPPORTED,
        "原文类型不在允许范围内",
        http_status=415,
        detail={"content_type": content_type, "allowed": list(allowed)},
    )


def storage_unavailable(message: str = "对象存储不可用，原文读取失败") -> AppError:
    return AppError(
        STORAGE_UNAVAILABLE,
        message,
        http_status=503,
        detail={"component": "storage"},
    )


def upload_too_large(size_mb: float, max_mb: int) -> AppError:
    return AppError(
        UPLOAD_TOO_LARGE,
        f"原文超过 {max_mb} MB 上限",
        http_status=413,
        detail={"size_mb": size_mb, "max_mb": max_mb},
    )


def minutes_missing(meeting_id: Any = None) -> AppError:
    return AppError(
        MINUTES_MISSING,
        "纪要未生成，请先调用 POST /api/v1/meetings/{id}/minutes",
        http_status=409,
        detail={} if meeting_id is None else {"meeting_id": str(meeting_id)},
    )


def minutes_revision_stale(revision: int, updated_at: Any) -> AppError:
    # `detail` 必须是可 JSON 序列化的纯量：传进来的可能是 `datetime`，统一按 ISO-8601 输出。
    stamp = updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at
    return AppError(
        MINUTES_REVISION_STALE,
        "纪要已更新，请重新拉取后再提交",
        http_status=409,
        detail={"revision": revision, "updated_at": stamp},
    )


def confirm_duplicated(current_status: str) -> AppError:
    return AppError(
        CONFIRM_DUPLICATED,
        "会议已确认，同一 Idempotency-Key 返回首次结果",
        http_status=409,
        detail={"current_status": current_status},
    )


def confirm_draft_missing(missing: list[str]) -> AppError:
    return AppError(
        CONFIRM_DRAFT_MISSING,
        "逐项确认引用了不存在的 draft_id，整批未生效",
        http_status=422,
        detail={"missing": list(missing)},
    )


def query_invalid(message: str = "query 需为 1—500 字符") -> AppError:
    return AppError(QUERY_INVALID, message, http_status=422, detail={"field": "query"})

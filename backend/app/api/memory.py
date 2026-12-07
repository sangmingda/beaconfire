"""记忆 REST 接口（docs/24 §24.3.1）。

组合根：仓储在这里随请求构造，服务层只拿到仓储 + `MemoryAdapter` 协议。
注意 `app/main.py` 已统一给模块路由加 `settings.api_prefix`（默认 `/api/v1`），
本模块的 `APIRouter` 不再重复声明 `/api/v1`，否则会变成 `/api/v1/api/v1/...`。
"""
from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response

from ..core.deps import ClockDep, MemoryDep, SessionDep, SettingsDep, WorkspaceDep, request_id
from ..core.envelope import ok
from ..repositories.memory import MemoryItemRepository, MemorySourceRepository
from ..schemas.common import page_params, paginate
from ..schemas.memory import (
    MemoryItemDTO,
    MemoryListQuery,
    MemorySearchRequest,
    MemoryStatus,
    MemoryType,
    MemoryWriteRequest,
)
from ..services.memory import MemoryService

router = APIRouter(tags=["memory"])


def build_service(
    session: SessionDep,
    workspace: WorkspaceDep,
    memory: MemoryDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> MemoryService:
    """按请求装配服务（仓储是唯一接触 Session 的层）。"""
    return MemoryService(
        MemoryItemRepository(session, workspace.id),
        MemorySourceRepository(session, workspace.id),
        memory,
        clock,
        settings,
    )


def _dump(dto: MemoryItemDTO) -> dict[str, Any]:
    return dto.model_dump(mode="json")


@router.post("/memories", status_code=201, summary="写入记忆（同 Workspace 内容相同则幂等返回）")
async def create_memory(
    body: MemoryWriteRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    workspace: WorkspaceDep,
    memory: MemoryDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    dto, deduped = await build_service(session, workspace, memory, clock, settings).write(body)
    # 命中既有条目时用 200 语义更准确：没有新建资源。
    response.status_code = 200 if deduped else 201
    return ok({**_dump(dto), "deduped": deduped}, request_id(request))


@router.post("/memories/search", summary="检索记忆（无命中返回空数组并标记数据不足）")
async def search_memories(
    body: MemorySearchRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    memory: MemoryDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    result = await build_service(session, workspace, memory, clock, settings).search(body)
    return ok(result.model_dump(mode="json"), request_id(request))


@router.get("/memories", summary="分页列出记忆")
async def list_memories(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    memory: MemoryDep,
    clock: ClockDep,
    settings: SettingsDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    memory_type: Annotated[MemoryType | None, Query()] = None,
    status: Annotated[MemoryStatus | None, Query()] = None,
) -> dict[str, Any]:
    query = MemoryListQuery(
        page=page, page_size=page_size, memory_type=memory_type, status=status
    )
    items, total = await build_service(session, workspace, memory, clock, settings).list_items(query)
    page_no, size = page_params(page, page_size)
    return ok(
        paginate([_dump(item) for item in items], total, page_no, size),
        request_id(request),
    )


@router.get("/memories/{memory_id}", summary="读取单条记忆")
async def get_memory(
    memory_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    memory: MemoryDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    dto = await build_service(session, workspace, memory, clock, settings).get(memory_id)
    return ok(_dump(dto), request_id(request))


@router.delete("/memories/{memory_id}", summary="软失效记忆（重复调用幂等）")
async def invalidate_memory(
    memory_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    memory: MemoryDep,
    clock: ClockDep,
    settings: SettingsDep,
    reason: Annotated[str, Query(min_length=1, max_length=200)] = "manual",
) -> dict[str, Any]:
    dto = await build_service(session, workspace, memory, clock, settings).invalidate(memory_id, reason)
    return ok(_dump(dto), request_id(request))

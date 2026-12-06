"""协作域接口：会议纪要、待办、决策（docs/23 §23.3）。

挂载约定：`app.main` 给所有模块 router 统一加上 `api_prefix`（/api/v1），
所以本文件只声明相对路径（/meetings、/actions、/decisions），
对外路径即 /api/v1/meetings 等。业务实现写在内部 `_routes` 上，
最后平铺进 `router`，便于顶层统一加 tags 与统一挂载前缀。
"""
from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from ..core import envelope
from ..core.deps import ClockDep, LLMDep, SessionDep, WorkspaceDep
from ..schemas.collab import (
    ActionItemPatch,
    DecisionCreateRequest,
    DecisionPatch,
    MeetingCreateRequest,
)
from ..services.collab import CollabService

router = APIRouter(tags=["collab"])
_routes = APIRouter(tags=["collab"])

PageArg = Annotated[int, Query(ge=1)]
PageSizeArg = Annotated[int, Query(ge=1, le=100)]


@_routes.post("/meetings")
async def create_meeting(
    payload: MeetingCreateRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """新建会议（状态 draft），只登记原文，不做抽取。"""
    service = CollabService(session, workspace.id, clock, llm)
    return envelope.ok(await service.create_meeting(payload), envelope.current_request_id(request))


@_routes.post("/meetings/{meeting_id}/minutes")
async def structure_meeting(
    meeting_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """结构化会议纪要：抽取 summary / 待办 / 决策；模型失败降级不报 500。"""
    service = CollabService(session, workspace.id, clock, llm)
    return envelope.ok(await service.structure(meeting_id), envelope.current_request_id(request))


@_routes.post("/meetings/{meeting_id}/confirm-sync")
async def confirm_meeting(
    meeting_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """确认纪要：structured → confirmed，重复确认幂等。"""
    service = CollabService(session, workspace.id, clock, llm)
    return envelope.ok(await service.confirm(meeting_id), envelope.current_request_id(request))


@_routes.get("/meetings")
async def list_meetings(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
    status: str | None = None,
    project_id: uuid.UUID | None = None,
    page: PageArg = 1,
    page_size: PageSizeArg = 20,
) -> dict[str, Any]:
    """会议分页列表，可按状态/项目过滤。"""
    service = CollabService(session, workspace.id, clock, llm)
    data = await service.list_meetings(
        status=status, project_id=project_id, page=page, page_size=page_size
    )
    return envelope.ok(data, envelope.current_request_id(request))


@_routes.get("/meetings/{meeting_id}")
async def get_meeting(
    meeting_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """会议详情，含待办与决策。"""
    service = CollabService(session, workspace.id, clock, llm)
    return envelope.ok(await service.get_meeting(meeting_id), envelope.current_request_id(request))


@_routes.get("/actions")
async def list_actions(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
    owner_id: uuid.UUID | None = None,
    status: str | None = None,
    project_id: uuid.UUID | None = None,
    page: PageArg = 1,
    page_size: PageSizeArg = 20,
) -> dict[str, Any]:
    """待办分页列表，可按责任人/状态/项目过滤。"""
    service = CollabService(session, workspace.id, clock, llm)
    data = await service.list_actions(
        owner_id=owner_id, status=status, project_id=project_id, page=page, page_size=page_size
    )
    return envelope.ok(data, envelope.current_request_id(request))


@_routes.patch("/actions/{action_id}")
async def update_action(
    action_id: uuid.UUID,
    payload: ActionItemPatch,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """更新待办；状态非法统一返回 10001。"""
    service = CollabService(session, workspace.id, clock, llm)
    return envelope.ok(await service.update_action(action_id, payload), envelope.current_request_id(request))


@_routes.get("/decisions")
async def list_decisions(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
    meeting_id: uuid.UUID | None = None,
    status: str | None = None,
    project_id: uuid.UUID | None = None,
    page: PageArg = 1,
    page_size: PageSizeArg = 20,
) -> dict[str, Any]:
    """决策分页列表，可按会议/状态/项目过滤。"""
    service = CollabService(session, workspace.id, clock, llm)
    data = await service.list_decisions(
        meeting_id=meeting_id, status=status, project_id=project_id, page=page, page_size=page_size
    )
    return envelope.ok(data, envelope.current_request_id(request))


@_routes.post("/decisions")
async def create_decision(
    payload: DecisionCreateRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """登记决策，默认 proposed。"""
    service = CollabService(session, workspace.id, clock, llm)
    return envelope.ok(await service.create_decision(payload), envelope.current_request_id(request))


@_routes.patch("/decisions/{decision_id}")
async def update_decision(
    decision_id: uuid.UUID,
    payload: DecisionPatch,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """更新决策：确认写 decided_at，替代仅限已确认 → superseded。"""
    service = CollabService(session, workspace.id, clock, llm)
    return envelope.ok(await service.update_decision(decision_id, payload), envelope.current_request_id(request))


router.include_router(_routes)

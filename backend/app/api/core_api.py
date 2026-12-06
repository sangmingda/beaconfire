"""核心域 API（M02）：Workspace 概览、成员、项目（docs/19 §19.3.2）。

依赖一律取自 `app/core/deps.py`：会话、时钟、Workspace 解析与适配器都只有一处实现，
本文件不重复声明，避免两套 `X-Workspace-Id` 语义各自漂移。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from ..core.deps import ClockDep, SessionDep, WorkspaceDep
from ..core.envelope import current_request_id, ok
from ..services.core import CoreService

# 不加 prefix：`app/main.py` 已统一以 `settings.api_prefix`（/api/v1）挂载路由
router = APIRouter(tags=["core"])


@router.get("/workspaces/current", summary="当前 Workspace 概览")
async def read_current_workspace(
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    request: Request,
) -> dict[str, Any]:
    service = CoreService(session, workspace, clock)
    return ok(await service.current(), current_request_id(request))


@router.get("/members", summary="成员列表（只读）")
async def read_members(
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    service = CoreService(session, workspace, clock)
    return ok(await service.list_members(page=page, page_size=page_size), current_request_id(request))


@router.get("/projects", summary="项目列表（分页，可按状态过滤）")
async def read_projects(
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    request: Request,
    status: str | None = Query(None, description="draft/active/paused/completed/archived"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    service = CoreService(session, workspace, clock)
    data = await service.list_projects(status=status, page=page, page_size=page_size)
    return ok(data, current_request_id(request))


@router.get("/projects/{project_id}", summary="项目详情")
async def read_project(
    project_id: str,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    request: Request,
) -> dict[str, Any]:
    service = CoreService(session, workspace, clock)
    return ok(await service.get_project(project_id), current_request_id(request))

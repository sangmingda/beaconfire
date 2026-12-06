"""Agent 运行域 API（M09）：运行记录与工具调用轨迹（docs/18 §18.6、docs/21 §21.6）。

只读接口：运行记录由草案生成链路内部写入，这里不提供任何变更入口，
避免「运行时轨迹」被外部改写而失去追溯价值。路由不自带 `/api/v1` 前缀，
统一由 `create_app()` 以 `settings.api_prefix` 挂载。
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query, Request

from ..core.deps import SessionDep, WorkspaceDep
from ..core.envelope import current_request_id, ok
from ..services.agent import AgentService

router = APIRouter(tags=["agent"])


@router.get("/agent/runs", summary="Agent 运行记录列表")
async def read_runs(
    session: SessionDep,
    workspace: WorkspaceDep,
    request: Request,
    purpose: str | None = Query(default=None, max_length=32, description="用途过滤"),
    status: str | None = Query(default=None, max_length=16, description="状态过滤"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """按创建时间倒序分页；`degraded=true` 表示该次运行走过降级路径。"""
    service = AgentService(session, workspace.id)
    data = await service.list_runs(
        purpose=purpose, status=status, page=page, page_size=page_size
    )
    return ok(data, current_request_id(request))


@router.get("/agent/runs/{run_id}", summary="Agent 运行记录详情")
async def read_run(
    run_id: uuid.UUID,
    session: SessionDep,
    workspace: WorkspaceDep,
    request: Request,
) -> dict[str, Any]:
    """含 `input` / `output` 与工具调用轨迹；缺失或跨 Workspace 一律 10004。"""
    service = AgentService(session, workspace.id)
    return ok(await service.get_run(run_id), current_request_id(request))

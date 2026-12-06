"""FastAPI 依赖：会话、时钟、Workspace 上下文。"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .clock import Clock, get_clock
from .config import Settings, get_settings
from .db import get_session
from .errors import WORKSPACE_REQUIRED, AppError, validation
from .models.core import Workspace

SessionDep = Annotated[AsyncSession, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


async def resolve_workspace(
    session: AsyncSession,
    settings: Settings,
    workspace_id: str | None,
) -> Workspace:
    stmt = select(Workspace)
    if workspace_id:
        try:
            wid = uuid.UUID(workspace_id)
        except ValueError as exc:
            raise validation("X-Workspace-Id 不是合法 UUID", header="X-Workspace-Id") from exc
        stmt = stmt.where(Workspace.id == wid)
    else:
        stmt = stmt.where(Workspace.slug == settings.default_workspace_slug)
    ws = (await session.execute(stmt)).scalar_one_or_none()
    if ws is None:
        if workspace_id:
            raise AppError(10004, "Workspace 不存在", http_status=404)
        raise AppError(WORKSPACE_REQUIRED, "未指定 Workspace，且默认 Workspace 未初始化", http_status=400)
    return ws


async def get_workspace(
    session: SessionDep,
    settings: SettingsDep,
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-Id")] = None,
) -> Workspace:
    return await resolve_workspace(session, settings, x_workspace_id)


WorkspaceDep = Annotated[Workspace, Depends(get_workspace)]


def request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "")

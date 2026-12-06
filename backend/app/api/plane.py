"""Plane 集成 REST 接口（docs/24 §24.4.7—§24.4.10）。

组合根：仓储在这里随请求构造，服务层只拿到仓储 + `PlaneConnector` 协议。
注意 `app/main.py` 已统一给模块路由加 `settings.api_prefix`（默认 `/api/v1`），
本模块的 `APIRouter` 不再重复声明 `/api/v1`，否则会变成 `/api/v1/api/v1/...`。
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from ..core.deps import ClockDep, PlaneDep, SessionDep, SettingsDep, WorkspaceDep, request_id
from ..core.envelope import ok
from ..repositories.integration import (
    ConnectorRepository,
    ExternalObjectRepository,
    WebhookEventRepository,
)
from ..schemas.plane import PlaneSyncRequest, WebhookEventRequest
from ..services.plane_sync import PlaneSyncService

router = APIRouter(tags=["plane"])


def build_service(
    session: SessionDep,
    workspace: WorkspaceDep,
    plane: PlaneDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> PlaneSyncService:
    """按请求装配服务（仓储是唯一接触 Session 的层）。"""
    return PlaneSyncService(
        objects=ExternalObjectRepository(session, workspace.id),
        events=WebhookEventRepository(session, workspace.id),
        connectors=ConnectorRepository(session, workspace.id),
        plane=plane,
        clock=clock,
        settings=settings,
    )


@router.get("/connectors", summary="列出当前 Workspace 的连接器")
async def list_connectors(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    plane: PlaneDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    dtos = await build_service(session, workspace, plane, clock, settings).list_connectors()
    return ok([dto.model_dump(mode="json") for dto in dtos], request_id(request))


@router.post("/plane/sync", summary="同步 Plane 项目与任务（按 external_key 幂等 upsert）")
async def sync_plane(
    body: PlaneSyncRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    plane: PlaneDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    report = await build_service(session, workspace, plane, clock, settings).sync(body)
    return ok(report.model_dump(mode="json"), request_id(request))


@router.post("/webhooks/plane", summary="Plane Webhook 入口（按 event_id 幂等）")
async def plane_webhook(
    body: WebhookEventRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    plane: PlaneDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    ack = await build_service(session, workspace, plane, clock, settings).handle_webhook(body)
    return ok(ack.model_dump(mode="json"), request_id(request))


@router.post("/webhooks/plane/retry", summary="重试到期的失败 Webhook 事件")
async def retry_webhooks(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    plane: PlaneDep,
    clock: ClockDep,
    settings: SettingsDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    result = await build_service(session, workspace, plane, clock, settings).retry_pending(limit)
    return ok(result.model_dump(mode="json"), request_id(request))

"""风险域接口：重算、快照查询、预警处置（docs/22 §22.3、§22.5）。

挂载约定：`app.main` 给模块 router 统一加 `api_prefix`（/api/v1），这里只写相对路径。
所有响应经 `envelope.ok()` 包装；等级对外首字母大写，库里仍存小写。
"""
from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from ..core import envelope
from ..core.deps import ClockDep, SessionDep, SettingsDep, WorkspaceDep
from ..core.errors import invalid_state, not_found, validation
from ..models.risk import Alert, RiskSnapshot
from ..repositories.risk import AlertRepository, RiskSnapshotRepository
from ..schemas.common import DataQuality, Trace, page_params, paginate
from ..schemas.risks import (
    AlertDTO,
    AlertUpdateRequest,
    RecomputeRequest,
    RecomputeResult,
    RiskSnapshotDTO,
    capitalize_level,
    normalize_level,
    normalize_status,
)
from ..services import risks as risk_service

router = APIRouter(tags=["risks"])

PageArg = Annotated[int, Query(ge=1)]
PageSizeArg = Annotated[int, Query(ge=1, le=100)]


def snapshot_dto(row: RiskSnapshot) -> dict[str, Any]:
    """快照 → 出参：复合分与 data_quality 从 `factors` 里展开。"""
    factors = dict(row.factors or {})
    quality = DataQuality(**factors.pop("data_quality", {}))
    dto = RiskSnapshotDTO(
        id=row.id,
        workspace_id=row.workspace_id,
        project_id=row.project_id,
        task_external_id=row.task_external_id,
        risk_type=row.risk_type,
        score=float(row.score),
        level=capitalize_level(row.level),
        algorithm_version=row.algorithm_version,
        factors=factors,
        sources=list(row.sources or []),
        primary_risk_type=factors.get("primary_risk_type"),
        data_quality=quality,
        computed_at=row.computed_at,
        created_at=row.created_at,
        trace=Trace(
            algorithm_version=row.algorithm_version,
            computed_at=row.computed_at,
            sources=list(row.sources or []),
            data_quality=quality,
        ),
    )
    return dto.model_dump(mode="json")


def alert_dto(row: Alert) -> dict[str, Any]:
    """预警 → 出参：`risk_type` 从 `dedup_key`（code:type:date）反推。"""
    parts = (row.dedup_key or "").split(":")
    dto = AlertDTO(
        id=row.id,
        workspace_id=row.workspace_id,
        project_id=row.project_id,
        risk_snapshot_id=row.risk_snapshot_id,
        risk_type=parts[1] if len(parts) == 3 else None,
        dedup_key=row.dedup_key,
        level=capitalize_level(row.level),
        title=row.title,
        detail=row.detail,
        status=row.status,
        resolved_at=row.resolved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
    return dto.model_dump(mode="json")


@router.post("/risks/recompute", summary="重算风险评分并生成预警")
async def recompute_risks(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    payload: RecomputeRequest | None = None,
) -> dict[str, Any]:
    """重算目标项目（省略则全部项目）的四维风险，落快照并为 high/critical 生成预警。"""
    project_id = payload.project_id if payload else None
    outcome = await risk_service.recompute(session, workspace.id, settings, clock, project_id=project_id)
    data = RecomputeResult(
        run_id=outcome.run_id,
        computed=outcome.computed,
        skipped=outcome.skipped,
        snapshots=[snapshot_dto(row) for row in outcome.snapshots],
        alerts_created=outcome.alerts_created,
        alerts_reused=outcome.alerts_reused,
        data_quality=DataQuality(**outcome.data_quality),
    )
    return envelope.ok(data.model_dump(mode="json"), envelope.current_request_id(request))


@router.get("/risks", summary="风险快照列表（分页、按项目/等级过滤）")
async def list_risks(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    project_id: uuid.UUID | None = None,
    level: str | None = Query(None, description="Low/Medium/High/Critical，大小写不敏感"),
    risk_type: str | None = Query(None, description="schedule/overdue/workload/dependency"),
    page: PageArg = 1,
    page_size: PageSizeArg = 20,
) -> dict[str, Any]:
    """按 `computed_at` 倒序返回快照。"""
    repo = RiskSnapshotRepository(session, workspace.id)
    page, page_size = page_params(page, page_size)
    stmt = repo.query(project_id=project_id, level=normalize_level(level), risk_type=risk_type)
    rows, total = await repo.page(stmt, page=page, page_size=page_size)
    items = [snapshot_dto(row) for row in rows]
    return envelope.ok(paginate(items, total, page, page_size), envelope.current_request_id(request))


@router.get("/risks/{risk_id}", summary="风险快照详情")
async def read_risk(risk_id: uuid.UUID, request: Request, session: SessionDep, workspace: WorkspaceDep) -> dict[str, Any]:
    """跨租户或不存在统一 404。"""
    repo = RiskSnapshotRepository(session, workspace.id)
    row = await repo.get(risk_id)
    if row is None:
        raise not_found("风险快照不存在")
    return envelope.ok(snapshot_dto(row), envelope.current_request_id(request))


@router.get("/alerts", summary="预警列表（分页、按状态/等级过滤）")
async def list_alerts(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    status: str | None = Query(None, description="open/acknowledged/resolved"),
    level: str | None = Query(None, description="Low/Medium/High/Critical"),
    project_id: uuid.UUID | None = None,
    risk_type: str | None = None,
    page: PageArg = 1,
    page_size: PageSizeArg = 20,
) -> dict[str, Any]:
    """按 `created_at` 倒序返回预警。"""
    repo = AlertRepository(session, workspace.id)
    page, page_size = page_params(page, page_size)
    stmt = repo.query(
        status=normalize_status(status), level=normalize_level(level), project_id=project_id, risk_type=risk_type
    )
    rows, total = await repo.page(stmt, page=page, page_size=page_size)
    items = [alert_dto(row) for row in rows]
    return envelope.ok(paginate(items, total, page, page_size), envelope.current_request_id(request))


@router.patch("/alerts/{alert_id}", summary="处置预警：确认 / 关闭 / 误报")
async def update_alert(
    alert_id: uuid.UUID,
    payload: AlertUpdateRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
) -> dict[str, Any]:
    """只允许 open/acknowledged/resolved；resolved 写 resolved_at，已关闭不可重开。"""
    repo = AlertRepository(session, workspace.id)
    alert = await repo.get(alert_id)
    if alert is None:
        raise not_found("预警不存在")
    target = normalize_status(payload.status)
    if target is None:
        raise validation("status 不能为空", field="status")
    if alert.status == "resolved" and target != "resolved":
        raise invalid_state("已关闭的预警不可重新打开")
    legacy = payload.status.strip().lower()
    resolution = payload.resolution or ("false_positive" if legacy in ("dismissed", "ignored") else None)
    alert.status = target
    if target == "resolved":
        alert.resolved_at = alert.resolved_at or clock.now()
    trail = [piece for piece in (f"resolution={resolution}" if resolution else "", f"note={payload.note}" if payload.note else "") if piece]
    if trail:
        alert.detail = f"{(alert.detail or '').rstrip()}\n[{target}] " + "；".join(trail)
    await repo.save(alert)
    # `updated_at` 由 SQL 侧 onupdate 生成，flush 后属性过期，需显式刷新再出参。
    await session.refresh(alert)
    return envelope.ok(alert_dto(alert), envelope.current_request_id(request))

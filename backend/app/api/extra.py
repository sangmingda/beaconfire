"""追加式接口：补齐前端契约（docs/26）需要、但既有模块没有落地的 5 个读/写端点。

本模块是**纯追加**，不改动任何既有路由或业务逻辑，只做三件事：
- 组合既有服务/仓储（`DashboardService`、`TaskDraftService`、`AlertRepository`），
  不复制第二套实现；
- 预警处置直接调用 `app.api.risks.update_alert()`（PATCH 的同一个函数），
  保证 ack 与 PATCH 的语义、痕迹、幂等行为完全一致；
- 数据不足时用 `data_quality.insufficient` 说话，不编造数据。

挂载约定与其它模块相同：`app.main` 统一加 `settings.api_prefix`（/api/v1），
这里只写相对路径，**不声明 `prefix`**。

与 docs/26 的已知差异（只记录，不改文档）：
- docs/26 第 146 行写 `GET /dashboard/risks` 直接返回数组，这里按仓库统一信封返回
  `{items, total, data_quality}`，避免列表接口出现两套形态；
- docs/26 第 156 行写 `POST /alerts/{id}/acknowledge`、`/resolve`，这里按任务口径落一个
  `/alerts/{alert_id}/ack`（语义 = 锁定/关闭，复用 PATCH 的 `resolved` 状态机）；
- docs/26 第 193 行里程碑挂在 `/dashboard/milestones` 且用 `horizon_days`，这里用
  `GET /milestones?project_id=&limit=`；后端没有里程碑数据源，固定返回数据不足。
"""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from pydantic import Field

from ..core.deps import ClockDep, LLMDep, SessionDep, SettingsDep, WorkspaceDep
from ..core.envelope import current_request_id, ok
from ..core.errors import validation
from ..repositories.core import ProjectRepository
from ..repositories.risk import AlertRepository, RiskSnapshotRepository
from ..schemas.common import ApiModel, paginate
from ..schemas.core import DataQuality
from ..schemas.risks import AlertUpdateRequest, capitalize_level, normalize_level
from ..schemas.tasks import DraftStatus, TaskDraft
from ..services.dashboard import DashboardService
from .risks import update_alert
from .tasks import build_service

router = APIRouter(tags=["extra"])

LimitArg = Annotated[int, Query(ge=1, le=50)]
MilestoneLimitArg = Annotated[int, Query(ge=1, le=100)]
PageArg = Annotated[int, Query(ge=1)]
PageSizeArg = Annotated[int, Query(ge=1, le=100)]


# ---------------------------------------------------------------- 出参模型


class RiskBoardItemDTO(ApiModel):
    """风险榜行：字段对齐前端 `RiskItem`，`narrative` 无人写就不填（不编造）。"""

    id: uuid.UUID
    risk_id: uuid.UUID
    snapshot_id: uuid.UUID
    project_id: uuid.UUID
    project_code: str | None = None
    project_name: str | None = None
    level: str
    score: float
    risk_type: str | None = None
    occurred_at: datetime
    updated_at: datetime
    open_alerts: int = 0
    sub_scores: dict[str, Any] = Field(default_factory=dict)
    narrative: str | None = None
    insufficient_data: bool = False
    missing: list[str] = Field(default_factory=list)
    trace: dict[str, Any] | None = None


class RiskBoardDTO(ApiModel):
    """`GET /dashboard/risks` 响应体；`total` 是过滤后、截断前的条数。"""

    items: list[RiskBoardItemDTO] = Field(default_factory=list)
    total: int = 0
    data_quality: DataQuality = Field(default_factory=DataQuality)


class DashboardQueryRequest(ApiModel):
    """`POST /dashboard/query` 请求体：只换传输层，字段名与前端契约一致（`query`）。

    说明：既有 GET 的查询参数叫 `q`，服务层报错也写 `field="q"`；这里不改服务层，
    所以入参叫 `query` 时，422 的 `detail.field` 仍是 `q`（已在交付说明里登记为差异）。
    """

    query: str = ""


class AlertAckRequest(ApiModel):
    """`POST /alerts/{alert_id}/ack` 请求体：`note` 可空。"""

    note: str | None = Field(None, max_length=500, description="处置备注，可空")


class MilestoneDTO(ApiModel):
    """占位模型：后端暂无里程碑数据源，保留形状免得前端再改一次契约。"""

    id: uuid.UUID
    project_id: uuid.UUID | None = None
    name: str
    due_date: datetime | None = None
    status: str = "unknown"


class MilestoneListDTO(ApiModel):
    items: list[MilestoneDTO] = Field(default_factory=list)
    total: int = 0
    data_quality: DataQuality = Field(default_factory=DataQuality)


# ---------------------------------------------------------------- 1. 风险榜


@router.get("/dashboard/risks", summary="Dashboard 风险榜：每项目最新风险快照")
async def dashboard_risks(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    level: str | None = Query(None, description="风险等级（大小写不敏感）：critical/high/medium/low"),
    limit: LimitArg = 10,
) -> dict[str, Any]:
    """每个项目取**最新**一条风险快照，再按 `level` 过滤、按分数倒序、截断到 `limit`。

    口径与 `GET /dashboard/overview` 的 `latest_snapshots()` 完全一致（docs/20 §20.4.7）：
    先按项目去重取最新，再过滤等级，所以 `level=critical` 表示「最新快照是 critical 的项目」，
    而不是「所有 critical 快照里的最新一条」。
    """
    target_level = normalize_level(level)  # 非法值由它抛 422（10001）

    snapshot_repo = RiskSnapshotRepository(session, workspace.id)
    latest = DashboardService.latest_snapshots(await snapshot_repo.list_all(snapshot_repo.query()))
    projects = {project.id: project for project in await ProjectRepository(session, workspace.id).list_all()}
    open_alerts = Counter(
        alert.project_id for alert in await AlertRepository(session, workspace.id).list_open()
    )

    rows: list[RiskBoardItemDTO] = []
    for project_id, snapshot in latest.items():
        snapshot_level = (snapshot.level or "").lower()
        if target_level is not None and snapshot_level != target_level:
            continue
        project = projects.get(project_id)
        factors = dict(snapshot.factors or {})
        factors.pop("data_quality", None)
        quality = dict((snapshot.factors or {}).get("data_quality") or {})
        occurred_at = snapshot.computed_at or snapshot.created_at
        rows.append(
            RiskBoardItemDTO(
                id=snapshot.id,
                risk_id=snapshot.id,
                snapshot_id=snapshot.id,
                project_id=project_id,
                project_code=project.code if project else None,
                project_name=project.name if project else None,
                level=capitalize_level(snapshot_level),
                score=round(float(snapshot.score or 0), 1),
                risk_type=snapshot.risk_type,
                occurred_at=occurred_at,
                updated_at=snapshot.created_at or occurred_at,
                open_alerts=open_alerts.get(project_id, 0),
                sub_scores=factors,
                narrative=None,
                insufficient_data=bool(quality.get("insufficient") or quality.get("missing")),
                missing=list(quality.get("missing") or []),
                trace={
                    "algorithm_version": snapshot.algorithm_version,
                    "computed_at": occurred_at.isoformat() if occurred_at else None,
                    "sources": list(snapshot.sources or []),
                    "data_quality": quality,
                },
            )
        )
    rows.sort(key=lambda item: (-item.score, item.project_code or "", str(item.project_id)))

    # 一个快照都没有时，空列表容易被误读成「没有风险」，必须显式声明数据不足。
    if not latest:
        quality_dto = DataQuality(
            insufficient=True,
            level="low",
            missing=["risk_snapshot_empty"],
            notes=["暂无风险快照，风险榜不可信；请先执行 POST /risks/recompute"],
        )
    else:
        quality_dto = DataQuality(insufficient=False, level="high", missing=[], notes=[])

    return ok(
        RiskBoardDTO(items=rows[:limit], total=len(rows), data_quality=quality_dto),
        current_request_id(request),
    )


# ---------------------------------------------------------------- 2. 里程碑


@router.get("/milestones", summary="里程碑列表（数据源未接入，固定返回数据不足）")
async def list_milestones(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    project_id: uuid.UUID | None = Query(None, description="按项目过滤（当前仅回显语义，不影响结论）"),
    limit: MilestoneLimitArg = 20,
) -> dict[str, Any]:
    """后端没有里程碑数据源（模型/仓储/同步均未落地），因此这里返回的是**数据不足**，
    不是「空列表」：`items=[]` 同时 `data_quality.insufficient=true`、
    `missing=["milestone_source_unavailable"]`，前端据此显示占位而不是「无里程碑」。

    参数 `project_id` / `limit` 先接受下来，等数据源落地后无需再改前端调用形状。
    """
    _ = (project_id, limit)  # 数据源未接入，参数暂不参与查询
    return ok(
        MilestoneListDTO(
            items=[],
            total=0,
            data_quality=DataQuality(
                insufficient=True,
                level="low",
                missing=["milestone_source_unavailable"],
                notes=["里程碑数据源未接入（无里程碑模型/仓储/同步），这里给数据不足而非空列表"],
            ),
        ),
        current_request_id(request),
    )


# ---------------------------------------------------------------- 3. 草案列表


def _dump(model: Any) -> dict[str, Any]:
    return model.model_dump(mode="json")


@router.get("/tasks/drafts", summary="任务草案列表（分页，按更新时间倒序）")
async def list_task_drafts(
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    page: PageArg = 1,
    page_size: PageSizeArg = 20,
    status: str | None = Query(None, description="按草案状态过滤：generated/edited/confirmed/synced/sync_failed/expired"),
) -> dict[str, Any]:
    """复用 `TaskDraftService` 的 DTO 与仓储，只读列出当前 Workspace 的草案；
    排序按 `updated_at` 倒序（最近编辑在前），`total` 是过滤后的总数。
    """
    if status is not None and status not in {item.value for item in DraftStatus}:
        allowed = "/".join(item.value for item in DraftStatus)
        raise validation(f"非法草案状态：{status}，可选值：{allowed}", field="status")

    service = build_service(session, workspace, clock, settings)
    items, total = await service.list_drafts(
        workspace_id=workspace.id, status=status, page=page, page_size=page_size
    )
    drafts: list[TaskDraft] = list(items)
    return ok(
        paginate([_dump(item) for item in drafts], total, page, page_size),
        current_request_id(request),
    )


# ---------------------------------------------------------------- 4. 问答 POST


@router.post("/dashboard/query", summary="自然语言问答（POST 版，与 GET 同一套服务逻辑）")
async def dashboard_query_post(
    payload: DashboardQueryRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    llm: LLMDep,
) -> dict[str, Any]:
    """与 `GET /dashboard/query` 共用 `DashboardService.query()`，只是入参从查询参数换成
    JSON 体 `{"query": "..."}`，出参仍是同一个 `QueryAnswerDTO`（不另写一套问答）。
    """
    service = DashboardService(session, workspace, clock=clock, llm=llm)
    return ok(await service.query(payload.query), current_request_id(request))


# ---------------------------------------------------------------- 5. 预警认领


@router.post("/alerts/{alert_id}/ack", summary="认领/关闭预警（幂等，复用 PATCH 的 resolved 语义）")
async def ack_alert(
    alert_id: uuid.UUID,
    payload: AlertAckRequest,
    request: Request,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
) -> dict[str, Any]:
    """把「锁定某条预警」落成既有状态机的 `resolved`：直接调用
    `app.api.risks.update_alert()`，所以痕迹写 `detail`、`resolved_at` 落库、
    跨 Workspace 一律 404 的行为与 `PATCH /alerts/{alert_id}` 完全一致。

    幂等：对已 `resolved` 的预警再 ack 一次返回 200 与同一对象（只追加一行处置痕迹），
    **不返回 409**——`resolved → resolved` 在既有状态机里是允许的。
    """
    return await update_alert(
        alert_id=alert_id,
        payload=AlertUpdateRequest(status="resolved", note=payload.note),
        request=request,
        session=session,
        workspace=workspace,
        clock=clock,
    )


__all__ = ["router"]

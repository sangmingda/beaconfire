"""任务引擎接口（M04）：草案生成、编辑、确认同步、任务查询（docs/21 §21.3）。

挂载约定：`app/main.py` 通过 `MODULE_ROUTERS` 自动收集本模块，并统一以
`settings.api_prefix`（/api/v1）挂载，所以这里只写相对路径，**不声明 `prefix`**。

与文档强绑定的三点：
- 草案创建是单数 `/tasks/draft`（§21.3 原文），其余草案接口是复数 `/tasks/drafts/{draft_id}`；
- 确认接口要求 `Idempotency-Key` 头部与请求体 `idempotency_key` 一致，缺失/不一致都按载荷错误
  （`10001`）处理；真正的幂等语义（同 Key 重放、异 Key 409）在服务层按 §21.9 判定；
- 校验失败一律由服务层抛 `AppError`，不依赖 FastAPI 原生 422 结构，避免错误体游离在统一信封之外。

`actor_id` 现在取 Workspace 的 `owner_id`：docs/18 的鉴权中间件尚未落地，没有真实登录用户，
先固定成可复现的值，接入鉴权后改成从 Request 上下文取。
"""
from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request

from ..adapters.factory import build_llm, build_memory, build_plane
from ..core.deps import ClockDep, SessionDep, SettingsDep, WorkspaceDep
from ..core.envelope import current_request_id, ok
from ..core.errors import validation
from ..models.core import Workspace
from ..repositories.agent import AgentRunRepository, TaskDraftRepository
from ..repositories.core import ProjectRepository, UserRepository, WorkspaceMemberRepository
from ..repositories.tasks import IdempotencyRepository, PlaneTaskRepository
from ..schemas.common import paginate
from ..schemas.tasks import (
    DraftConfirmRequest,
    DraftPatch,
    TaskConfirmResult,
    TaskDraft,
    TaskDraftRequest,
    TaskListQuery,
)
from ..services.tasks import TaskDraftService, TaskEngineConfig

router = APIRouter(tags=["tasks"])


def build_service(
    session: Any,
    workspace: Workspace,
    clock: Any,
    settings: Any,
) -> TaskDraftService:
    """按 §21.3 的依赖清单装配服务：仓储绑定当前 Workspace，适配器由工厂按配置选择实现。"""
    return TaskDraftService(
        drafts=TaskDraftRepository(session, workspace.id),
        projects=ProjectRepository(session, workspace.id),
        users=UserRepository(session, workspace.id),
        tasks=PlaneTaskRepository(session, workspace.id),
        idem=IdempotencyRepository(session),
        llm=build_llm(settings),
        memory=build_memory(session, workspace.id, settings),
        plane=build_plane(session, workspace.id, settings),
        clock=clock,
        config=TaskEngineConfig.from_settings(settings),
        runs=AgentRunRepository(session, workspace.id),
        members=WorkspaceMemberRepository(session, workspace.id),
    )


@router.post("/tasks/draft", summary="自然语言生成任务草案")
async def create_task_draft(
    payload: TaskDraftRequest,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    request: Request,
) -> dict[str, Any]:
    """只读编排：生成草案不写 Plane，`status=generated` 且没有 Plane 任务 id（§21.3 端点 1）。"""
    service = build_service(session, workspace, clock, settings)
    draft = await service.create_draft(
        workspace_id=workspace.id, actor_id=workspace.owner_id, req=payload
    )
    return ok(_dump(draft), current_request_id(request))


@router.get("/tasks/drafts/{draft_id}", summary="任务草案详情")
async def read_task_draft(
    draft_id: uuid.UUID,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    request: Request,
) -> dict[str, Any]:
    """跨 Workspace 与不存在同码同文案（40002）；TTL 过期先落 `expired` 再返回 40001。"""
    service = build_service(session, workspace, clock, settings)
    draft = await service.get_draft(workspace_id=workspace.id, draft_id=draft_id)
    return ok(_dump(draft), current_request_id(request))


@router.patch("/tasks/drafts/{draft_id}", summary="编辑任务草案")
async def update_task_draft(
    draft_id: uuid.UUID,
    payload: DraftPatch,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    request: Request,
) -> dict[str, Any]:
    """只有 `generated`/`edited` 可改；被编辑过的字段记进 `edited_fields`，模型不再覆盖。"""
    service = build_service(session, workspace, clock, settings)
    draft = await service.update_draft(
        workspace_id=workspace.id,
        draft_id=draft_id,
        actor_id=workspace.owner_id,
        patch=payload,
        expected_version=payload.expected_version,
    )
    return ok(_dump(draft), current_request_id(request))


@router.post("/tasks/drafts/{draft_id}/confirm", summary="确认草案并同步到 Plane")
async def confirm_task_draft(
    draft_id: uuid.UUID,
    payload: DraftConfirmRequest,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    """成功转 `synced` 并回填映射；Plane 失败返回 503 + 40008，草案留 `sync_failed` 可重试。"""
    if not idempotency_key:
        raise validation("缺少 Idempotency-Key 头部", header="Idempotency-Key")
    service = build_service(session, workspace, clock, settings)
    result = await service.confirm_and_sync(
        workspace_id=workspace.id,
        draft_id=draft_id,
        actor_id=workspace.owner_id,
        req=payload,
        idempotency_key=idempotency_key,
    )
    return ok(_dump(result), current_request_id(request))


@router.get("/tasks", summary="任务列表（按项目、状态、优先级、负责人过滤）")
async def list_tasks(
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    request: Request,
    query: Annotated[TaskListQuery, Query()] = TaskListQuery(),  # noqa: B008 — FastAPI 依赖注入写法
) -> dict[str, Any]:
    """任务事实来自 Plane；`total` 是过滤后的总数，排序只按白名单字段，不做隐式重排。"""
    service = build_service(session, workspace, clock, settings)
    items, total = await service.list_tasks(workspace_id=workspace.id, query=query)
    page, page_size = query.page, query.page_size
    return ok(
        paginate([_dump(item) for item in items], total, page, page_size),
        current_request_id(request),
    )


@router.get("/tasks/{task_id}", summary="任务详情")
async def read_task(
    task_id: str,
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    request: Request,
) -> dict[str, Any]:
    """Plane 有则读 Plane；只有本地映射、Plane 已删时用映射快照兜底；两者都没有是 40014。"""
    service = build_service(session, workspace, clock, settings)
    task = await service.get_task(workspace_id=workspace.id, task_id=task_id)
    return ok(_dump(task), current_request_id(request))


def _dump(model: Any) -> dict[str, Any]:
    return model.model_dump(mode="json")

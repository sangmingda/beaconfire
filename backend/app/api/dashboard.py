"""Dashboard API（M10）：概览、按项目聚合、自然语言问答（docs/20 §20.4 / §20.8）。

依赖统一取自 `app/core/deps.py`（`SessionDep` / `ClockDep` / `SettingsDep` / `WorkspaceDep` / `LLMDep`）：
本模块被 `app/main.py` 通过 `_collect_routers()` 自动收集，导入失败会让整个 Dashboard 路由被静默跳过。
路由不自带 `/api/v1` 前缀，统一由 `create_app()` 以 `settings.api_prefix` 挂载。

问答接口是只读检索，按 docs/20 §20.9 不要求 `Idempotency-Key`；参数错误走 30001（422），
空问题、超长问题由服务层判定，避免 FastAPI 默认 422 结构游离在统一信封之外。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from ..core.deps import ClockDep, LLMDep, SessionDep, SettingsDep, WorkspaceDep
from ..core.envelope import current_request_id, ok
from ..services.dashboard import DashboardService

router = APIRouter(tags=["dashboard"])



@router.get("/dashboard/overview", summary="Dashboard 概览")
async def read_overview(
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    request: Request,
) -> dict[str, Any]:
    """workspace + 项目 + KPI + 风险分布 + 任务状态分布 + 近期告警，全部来自真实聚合。"""
    service = DashboardService(session, workspace, clock=clock)
    return ok(await service.overview(), current_request_id(request))


@router.get("/dashboard/projects", summary="Dashboard 项目聚合")
async def read_projects(
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    request: Request,
) -> dict[str, Any]:
    """每项目：最新风险分/等级（只读 M05 快照）+ 任务完成情况 + 未关闭告警数。"""
    service = DashboardService(session, workspace, clock=clock)
    return ok(await service.projects(), current_request_id(request))


@router.get("/dashboard/query", summary="Dashboard 自然语言问答（意图白名单）")
async def read_query(
    session: SessionDep,
    workspace: WorkspaceDep,
    clock: ClockDep,
    settings: SettingsDep,
    llm: LLMDep,
    request: Request,
    q: str = Query("", description="自然语言问题，1-500 字"),
) -> dict[str, Any]:
    """只回答白名单意图；模型不可用或意图越界时返回 `unsupported: true`，不猜数。"""
    _ = settings  # 预留：docs/20 §20.6 的 DASHBOARD_QUERY_* 配置项尚未进入 Settings
    service = DashboardService(session, workspace, clock=clock, llm=llm)
    return ok(await service.query(q), current_request_id(request))

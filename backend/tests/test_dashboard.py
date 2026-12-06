"""M02 / M10 接口测试：Workspace、成员、项目、Dashboard 聚合与自然语言问答。

测试自带一个只挂载 `core_api` / `dashboard` 的 FastAPI 实例，而不是复用
`app.main.create_app()`：`_collect_routers()` 会把 `app/api/` 下所有模块一并导入，
任一模块（其他模块由别的开发者并行编写）导入失败都会污染本文件的结果。
挂载前缀与 `create_app()` 一致（`settings.api_prefix` = `/api/v1`），因此
这里的 URL 与线上口径完全相同。
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.core import envelope

API = "/api/v1"


def make_app() -> FastAPI:
    """只挂载本任务负责的两个路由模块，前缀与 `create_app()` 保持一致。"""
    from app.api import core_api
    from app.api import dashboard as dashboard_api

    app = FastAPI()
    envelope.install_middleware(app)
    envelope.install_error_handlers(app)
    app.include_router(core_api.router, prefix=API)
    app.include_router(dashboard_api.router, prefix=API)
    return app


@pytest.fixture
async def api(db: None) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=make_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def payload(response: httpx.Response) -> dict[str, Any]:
    """断言统一信封并返回 `data`。"""
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == 0, body
    assert body["message"] == "success"
    return body["data"]


async def _seed(session: Any) -> dict[str, Any]:
    from app.demo.seed import seed

    return await seed(session)


async def test_overview_kpis_match_seed(api: httpx.AsyncClient, session: Any) -> None:
    """概览 KPI 全部来自真实聚合：与种子数据逐项对齐。"""
    await _seed(session)
    data = payload(await api.get(f"{API}/dashboard/overview"))

    kpis = data["kpis"]
    assert kpis["project_count"] == 2
    assert kpis["active_projects"] == 2
    assert kpis["open_tasks"] == 6
    assert kpis["overdue_tasks"] == 1
    assert kpis["open_alerts"] == 2
    assert kpis["meetings_this_week"] == 1
    assert kpis["high_risk_count"] == data["risks"]["critical"] + data["risks"]["high"] >= 1

    # 任务真值来自 Plane 任务快照：状态原样保留，不与 KPI 打架
    assert sum(data["tasks_by_status"].values()) == kpis["open_tasks"]
    assert data["tasks_by_status"]["in_progress"] == 2
    # 每个项目取最新一条风险快照：OPS 必然 critical，BF 的两条同刻快照只能命中一条
    assert data["risks"]["critical"] == 1
    assert data["risks"]["critical"] + data["risks"]["high"] + data["risks"]["medium"] == 2
    assert data["data_quality"]["insufficient"] is False
    assert len(data["projects"]) == 2
    assert len(data["recent_alerts"]) == 2
    # 误差异常容易被四舍五入掩盖，显式比对一次进度值
    progress = {item["code"]: item["progress"] for item in data["projects"]}
    assert progress["BF"] == pytest.approx(45.0, abs=0.1)
    assert progress["OPS"] == pytest.approx(70.0, abs=0.1)


async def test_overview_without_tasks_marks_insufficient(api: httpx.AsyncClient, workspace: dict[str, Any]) -> None:
    """有项目无任务快照：任务类指标为 0，且必须显式标记数据不足。"""
    data = payload(await api.get(f"{API}/dashboard/overview"))

    quality = data["data_quality"]
    assert quality["insufficient"] is True
    assert "task" in quality["missing"]
    assert "risk_snapshot" in quality["missing"]
    assert data["kpis"]["project_count"] == 2
    assert data["kpis"]["open_tasks"] == 0
    assert data["kpis"]["overdue_tasks"] == 0
    assert all(item["task_total"] == 0 for item in data["projects"])
    assert all(item["risk_score"] is None for item in data["projects"])


async def test_overview_without_projects_marks_insufficient(api: httpx.AsyncClient, session: Any) -> None:
    """空 Workspace：缺失维度写进 `missing`，而不是编一个 0 糊过去。"""
    from app.models.core import User, Workspace

    owner = User(email=f"empty-{uuid.uuid4().hex[:8]}@beaconfire.local", display_name="空空间管理员")
    session.add(owner)
    await session.flush()
    empty = Workspace(name="空空间", slug=f"empty-{uuid.uuid4().hex[:8]}", owner_id=owner.id)
    session.add(empty)
    await session.commit()

    data = payload(await api.get(f"{API}/dashboard/overview", headers={"X-Workspace-Id": str(empty.id)}))
    assert data["workspace_id"] == str(empty.id)
    assert data["projects"] == []
    assert data["kpis"]["project_count"] == 0
    assert data["data_quality"]["insufficient"] is True
    assert "project" in data["data_quality"]["missing"]


async def test_project_stats_field_completeness(api: httpx.AsyncClient, session: Any) -> None:
    """按项目聚合：字段齐全，且与概览口径一致。"""
    await _seed(session)
    data = payload(await api.get(f"{API}/dashboard/projects"))

    assert data["computed_at"]
    assert len(data["items"]) == 2
    keys = {"project", "risk_score", "risk_level", "task_total", "task_done", "overdue", "open_alerts"}
    for item in data["items"]:
        assert keys <= set(item)
        assert {"code", "name", "progress", "status", "owner", "start_date", "due_date",
                "task_count", "open_task_count"} <= set(item["project"])

    by_code = {item["project"]["code"]: item for item in data["items"]}
    assert by_code["OPS"]["risk_score"] == pytest.approx(82.5, abs=0.1)
    assert by_code["OPS"]["risk_level"] == "Critical"
    assert by_code["OPS"]["task_total"] == 2
    assert by_code["OPS"]["overdue"] == 1
    assert by_code["OPS"]["open_alerts"] == 1
    assert by_code["BF"]["task_total"] == 4
    assert by_code["BF"]["task_done"] == 0
    assert by_code["BF"]["risk_score"] in {61.0, 33.5}
    assert by_code["BF"]["risk_level"] in {"High", "Medium"}

    overview = payload(await api.get(f"{API}/dashboard/overview"))
    assert sum(item["overdue"] for item in data["items"]) == overview["kpis"]["overdue_tasks"]


async def test_query_whitelist_hit(api: httpx.AsyncClient, session: Any) -> None:
    """命中白名单：答案里的数字必须能在 `basis[]` 里找到出处。"""
    await _seed(session)
    data = payload(await api.get(f"{API}/dashboard/query", params={"q": "现在有哪些逾期任务？"}))

    assert data["intent"] == "tasks_overdue"
    assert data["unsupported"] is False
    assert data["data_quality"]["insufficient"] is False
    assert data["basis"], "回答必须带指标依据"
    basis = {item["metric"]: item["value"] for item in data["basis"]}
    overview = payload(await api.get(f"{API}/dashboard/overview"))
    assert basis["overdue_tasks"] == overview["kpis"]["overdue_tasks"] == 1
    assert "1" in data["answer"]
    assert all(source["type"] == "plane_task" for source in data["sources"])


async def test_query_whitelist_miss_returns_unsupported(api: httpx.AsyncClient, session: Any) -> None:
    """未命中白名单：不猜、不编，`intent` 为 null 且标记数据不足。"""
    await _seed(session)
    data = payload(await api.get(f"{API}/dashboard/query", params={"q": "今天晚饭吃什么？"}))

    assert data["intent"] is None
    assert data["unsupported"] is True
    assert data["data_quality"]["insufficient"] is True
    assert "intent_unknown" in data["data_quality"]["missing"]
    assert data["sources"] == []
    assert data["basis"] == []


async def test_query_rejects_empty_and_oversized_question(api: httpx.AsyncClient, session: Any) -> None:
    """参数边界：空问题与超长问题都按 30001 拒绝。"""
    await _seed(session)
    empty = await api.get(f"{API}/dashboard/query", params={"q": "   "})
    assert empty.status_code == 422
    assert empty.json()["code"] == 30001

    too_long = await api.get(f"{API}/dashboard/query", params={"q": "项目" * 300})
    assert too_long.status_code == 422
    assert too_long.json()["code"] == 30001


async def test_projects_pagination_boundaries(api: httpx.AsyncClient, workspace: dict[str, Any]) -> None:
    """分页边界：总数不受分页影响，越界页返回空列表而非报错。"""
    first = payload(await api.get(f"{API}/projects", params={"page": 1, "page_size": 1}))
    second = payload(await api.get(f"{API}/projects", params={"page": 2, "page_size": 1}))
    beyond = payload(await api.get(f"{API}/projects", params={"page": 9, "page_size": 1}))

    assert (first["total"], first["page"], first["page_size"]) == (2, 1, 1)
    assert len(first["items"]) == 1
    assert len(second["items"]) == 1
    assert first["items"][0]["code"] != second["items"][0]["code"]
    assert beyond["items"] == []
    assert beyond["total"] == 2

    active = payload(await api.get(f"{API}/projects", params={"status": "active"}))
    assert active["total"] == 2
    draft = payload(await api.get(f"{API}/projects", params={"status": "draft"}))
    assert draft["items"] == []

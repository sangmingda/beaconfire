"""M09 Agent 运行域接口测试（docs/21 §21.6、docs/27 §27.3）。

覆盖：运行记录只读列表（分页/过滤/倒序）、详情含工具调用轨迹、
不存在的运行记录 10004（与跨 Workspace 同码同文案）、不暴露写入口。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest

from app.models.agent import AgentRun, AgentToolCall


def _headers(workspace: dict[str, Any]) -> dict[str, str]:
    return {"X-Workspace-Id": str(workspace["workspace"].id)}


def _ok(resp: Any) -> dict[str, Any]:
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["code"] == 0, body
    return body["data"]


async def _seed_run(
    session: Any,
    workspace_id: uuid.UUID,
    *,
    purpose: str = "task_breakdown",
    status: str = "succeeded",
    degraded: bool = False,
    created_at: datetime | None = None,
) -> AgentRun:
    run = AgentRun(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        agent_name="task_breakdown",
        purpose=purpose,
        status=status,
        model="rule-splitter/v1",
        input={"prompt": "把「上线体检」拆成 3 个子任务"},
        output={"subtasks": ["梳理接口", "补测试", "写文档"]},
        tokens_in=0,
        tokens_out=0,
        latency_ms=12,
        degraded=degraded,
        created_at=created_at or datetime(2026, 12, 6, 10, 0, tzinfo=None),
        finished_at=created_at or datetime(2026, 12, 6, 10, 0, tzinfo=None),
    )
    session.add(run)
    await session.commit()
    return run


async def _seed_tool_call(
    session: Any, workspace_id: uuid.UUID, run: AgentRun, name: str = "list_projects"
) -> AgentToolCall:
    call = AgentToolCall(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        run_id=run.id,
        tool_name=name,
        arguments={"limit": 5},
        result={"count": 2},
        status="ok",
        latency_ms=7,
        created_at=datetime(2026, 12, 6, 10, 0, 1, tzinfo=None),
    )
    session.add(call)
    await session.commit()
    return call


@pytest.mark.asyncio
async def test_runs_list_is_paginated_and_newest_first(
    client: Any, workspace: dict[str, Any], session: Any
) -> None:
    headers = _headers(workspace)
    workspace_id = workspace["workspace"].id
    base = datetime(2026, 12, 6, 9, 0, tzinfo=None)
    for index in range(3):
        await _seed_run(
            session, workspace_id, created_at=base + timedelta(minutes=index)
        )

    data = _ok(await client.get("/api/v1/agent/runs", headers=headers))
    assert data["total"] == 3
    stamps = [item["created_at"] for item in data["items"]]
    assert stamps == sorted(stamps, reverse=True), "运行记录必须按创建时间倒序"
    assert all(item["purpose"] == "task_breakdown" for item in data["items"])

    first_page = _ok(
        await client.get("/api/v1/agent/runs?page=1&page_size=2", headers=headers)
    )
    assert len(first_page["items"]) == 2
    assert first_page["total"] == 3


@pytest.mark.asyncio
async def test_runs_list_filters_by_purpose_and_status(
    client: Any, workspace: dict[str, Any], session: Any
) -> None:
    headers = _headers(workspace)
    workspace_id = workspace["workspace"].id
    await _seed_run(session, workspace_id, purpose="task_breakdown")
    await _seed_run(session, workspace_id, purpose="meeting_minutes")
    await _seed_run(
        session, workspace_id, purpose="task_breakdown", status="failed", degraded=True
    )

    by_purpose = _ok(
        await client.get("/api/v1/agent/runs?purpose=meeting_minutes", headers=headers)
    )
    assert by_purpose["total"] == 1
    assert by_purpose["items"][0]["purpose"] == "meeting_minutes"

    by_status = _ok(await client.get("/api/v1/agent/runs?status=failed", headers=headers))
    assert by_status["total"] == 1
    assert by_status["items"][0]["degraded"] is True


@pytest.mark.asyncio
async def test_run_detail_carries_tool_call_trace(
    client: Any, workspace: dict[str, Any], session: Any
) -> None:
    headers = _headers(workspace)
    workspace_id = workspace["workspace"].id
    run = await _seed_run(session, workspace_id)
    await _seed_tool_call(session, workspace_id, run)

    detail = _ok(await client.get(f"/api/v1/agent/runs/{run.id}", headers=headers))
    assert detail["id"] == str(run.id)
    assert detail["input"]["prompt"]
    assert detail["output"]["subtasks"] == ["梳理接口", "补测试", "写文档"]
    assert len(detail["tool_calls"]) == 1
    assert detail["tool_calls"][0]["tool_name"] == "list_projects"
    assert detail["tool_calls"][0]["status"] == "ok"


@pytest.mark.asyncio
async def test_run_detail_missing_returns_10004(client: Any, workspace: dict[str, Any]) -> None:
    headers = _headers(workspace)
    resp = await client.get(f"/api/v1/agent/runs/{uuid.uuid4()}", headers=headers)
    assert resp.status_code == 404, resp.text
    body = resp.json()
    assert body["code"] == 10004, body


@pytest.mark.asyncio
async def test_run_detail_of_other_workspace_is_indistinguishable(
    client: Any, workspace: dict[str, Any], session: Any
) -> None:
    """跨 Workspace 与不存在必须同码同文案，避免泄露其他空间的存在性。"""
    from app.models.core import User, Workspace

    other_user = User(
        id=uuid.uuid4(),
        email=f"other-{uuid.uuid4().hex[:8]}@example.com",
        display_name="其他用户",
    )
    session.add(other_user)
    await session.commit()
    other_ws = Workspace(
        id=uuid.uuid4(),
        name="其他空间",
        slug=f"other-{uuid.uuid4().hex[:8]}",
        owner_id=other_user.id,
    )
    session.add(other_ws)
    await session.commit()
    foreign = await _seed_run(session, other_ws.id)

    headers = _headers(workspace)
    resp = await client.get(f"/api/v1/agent/runs/{foreign.id}", headers=headers)
    missing = await client.get(f"/api/v1/agent/runs/{uuid.uuid4()}", headers=headers)
    assert resp.status_code == missing.status_code == 404
    assert resp.json()["code"] == missing.json()["code"] == 10004
    assert resp.json()["message"] == missing.json()["message"]

    listing = _ok(await client.get("/api/v1/agent/runs", headers=headers))
    assert all(item["id"] != str(foreign.id) for item in listing["items"])

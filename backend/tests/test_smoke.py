"""骨架冒烟：证明测试基建、建表、种子、适配器与 /healthz 都可离线工作。"""
from __future__ import annotations

import pytest

from app import models  # noqa: F401  注册 18 张表
from app.adapters.factory import build_llm, build_memory, build_plane
from app.core.config import get_settings
from app.core.db import session_scope
from app.demo.seed import seed
from app.models.base import Base


@pytest.mark.unit
async def test_all_tables_created(db) -> None:
    names = set(Base.metadata.tables)
    assert len(names) == 18, sorted(names)


@pytest.mark.unit
async def test_seed_is_idempotent(db) -> None:
    async with session_scope() as session:
        first = await seed(session)
        second = await seed(session)
    assert first["created"] is True
    assert second["created"] is False, "重复种子不应重复写入"
    assert first["projects"] == second["projects"]
    assert first["tasks"] == 6
    assert first["alerts"] == 2


@pytest.mark.unit
async def test_healthz(client) -> None:
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["status"] == "ok"
    assert body["data"]["db"] is True


@pytest.mark.contract
async def test_adapters_satisfy_protocols(db, workspace) -> None:
    settings = get_settings()
    ws_id = workspace["workspace"].id
    llm = build_llm(settings)
    assert hasattr(llm, "complete")

    async with session_scope() as session:
        plane = build_plane(session, ws_id, settings)
        memory = build_memory(session, ws_id, settings)
        projects = await plane.list_projects(workspace_id=ws_id)
        result = await memory.search(workspace_id=ws_id, query="告警聚合", top_k=3)
    assert projects == [], "空 Workspace 应返回空项目列表（数据不足而不是编造）"
    assert result.items == []

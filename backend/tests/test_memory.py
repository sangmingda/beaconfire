"""M07 记忆 / M08 Plane 集成契约测试（docs/24 §24.4—§24.6）。

覆盖：正文哈希去重幂等、检索 top_k 上限、无命中标记数据不足、软失效幂等且不删行、
Webhook 重复投递、失败退避与重试、超过重试上限进死信、Plane 同步 upsert 幂等。
全部走本地适配器，不出网。
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

from app import models  # noqa: F401  注册全部表
from app.core.db import session_scope
from app.models.integration import Connector, ExternalObject
from app.repositories.integration import (
    ConnectorRepository,
    ExternalObjectRepository,
    WebhookEventRepository,
)
from app.repositories.memory import MemoryItemRepository
from app.services.plane_sync import dedup_key_for


async def _write_memory(client: Any, content: str, **extra: Any) -> dict[str, Any]:
    """写一条记忆并返回 `data`（首次写入应为 201）。"""
    resp = await client.post("/api/v1/memories", json={"content": content, **extra})
    assert resp.status_code in (200, 201), resp.text
    assert resp.json()["code"] == 0
    return resp.json()["data"]


async def _post_webhook(client: Any, **body: Any) -> dict[str, Any]:
    resp = await client.post("/api/v1/webhooks/plane", json=body)
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["code"] == 0, payload
    return payload["data"]


@pytest.mark.contract
async def test_memory_write_dedup_is_idempotent(client, workspace) -> None:
    first = await _write_memory(client, "Plane 与本地任务需要幂等同步", memory_type="technical")
    assert first["deduped"] is False

    # 仅空白不同（含全角外的多空格）仍应命中同一条记忆。
    resp = await client.post(
        "/api/v1/memories", json={"content": "Plane  与本地任务需要幂等同步  "}
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["deduped"] is True
    assert data["id"] == first["id"]
    assert data["content_hash"] == first["content_hash"]
    assert data["memory_type"] == "technical"


@pytest.mark.contract
async def test_memory_search_top_k_over_limit_rejected(client, workspace) -> None:
    await _write_memory(client, "检索上限由配置 memory_top_k_max 控制")
    resp = await client.post("/api/v1/memories/search", json={"query": "检索上限", "top_k": 51})
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == 10001
    assert body["detail"]["max"] == 50


@pytest.mark.contract
async def test_memory_search_without_hits_reports_insufficient(client, workspace) -> None:
    await _write_memory(client, "记忆服务只读本地快照，不联网")
    data = (
        await client.post("/api/v1/memories/search", json={"query": "量子退火采购预算"})
    ).json()["data"]
    assert data["items"] == [], "无命中必须返回空数组，不允许编造"
    assert data["total"] == 0
    assert data["degraded"] is False
    assert data["data_quality"]["insufficient"] is True
    assert "memory_hits" in data["data_quality"]["missing"]


@pytest.mark.contract
async def test_memory_invalidate_is_idempotent_and_keeps_row(client, workspace) -> None:
    item = await _write_memory(client, "这条记忆会被软失效，但行必须保留")
    ws_id = workspace["workspace"].id

    first = await client.delete(f"/api/v1/memories/{item['id']}")
    second = await client.delete(f"/api/v1/memories/{item['id']}")
    assert first.status_code == 200 and second.status_code == 200, second.text
    assert first.json()["data"]["status"] == "invalidated"
    assert second.json()["data"]["invalidated_at"] == first.json()["data"]["invalidated_at"]

    async with session_scope() as session:
        row = await MemoryItemRepository(session, ws_id).get(uuid.UUID(item["id"]))
    assert row is not None, "软失效不允许物理删除"
    assert row.status == "invalidated"
    assert row.content_hash == item["content_hash"]


@pytest.mark.contract
async def test_memory_list_filter_and_missing_get(client, workspace) -> None:
    await _write_memory(client, "决策：alpha 阶段只跑本地后端", memory_type="decision", importance=0.9)
    await _write_memory(client, "技术：SQLAlchemy 异步会话按 Workspace 隔离", memory_type="technical")

    data = (await client.get("/api/v1/memories", params={"memory_type": "decision"})).json()["data"]
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["memory_type"] == "decision"
    assert data["items"][0]["review_status"] == "pending", "决策类记忆需人工复核"

    missing = await client.get("/api/v1/memories/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
    assert missing.json()["code"] == 10004


@pytest.mark.contract
async def test_memory_sources_come_from_table(client, workspace) -> None:
    """记忆必须可追溯（docs/07）：来源取自 `memory.memory_sources`，不是拍脑袋拼的。"""
    item = await _write_memory(client, "决策：来源必须落库可追溯", memory_type="decision")
    memory_id = uuid.UUID(item["id"])

    async with session_scope() as session:
        session.add(
            models.MemorySource(
                workspace_id=workspace["workspace"].id,
                memory_item_id=memory_id,
                source_type="platform_project",
                label="烽火台平台 · 测试来源",
            )
        )
        await session.commit()

    listed = (await client.get("/api/v1/memories")).json()["data"]["items"]
    row = next(i for i in listed if i["id"] == item["id"])
    assert row["sources"] == [
        {"type": "platform_project", "id": None, "label": "烽火台平台 · 测试来源"}
    ], f"列表页来源应来自 memory_sources 表，实际 {row['sources']}"

    searched = (
        await client.post("/api/v1/memories/search", json={"query": "来源必须落库可追溯"})
    ).json()["data"]["items"]
    assert searched, "刚写入的记忆应能检索到"
    assert searched[0]["source"]["label"] == "烽火台平台 · 测试来源"
    assert searched[0]["source"]["type"] == "platform_project"


@pytest.mark.contract
async def test_plane_webhook_duplicate_is_idempotent(client, workspace) -> None:
    event = {
        "event_id": "evt-001",
        "object_type": "plane_task",
        "action": "created",
        "payload": {
            "object_id": "plane-task-001",
            "title": "补齐数据字典",
            "status": "todo",
            "project_external_id": "plane-project-bf",
        },
    }
    first = await _post_webhook(client, **event)
    second = await _post_webhook(client, **event)
    assert first["duplicate"] is False and first["status"] == "processed"
    assert second["duplicate"] is True and second["status"] == "duplicate"
    assert first["dedup_key"] == second["dedup_key"]

    async with session_scope() as session:
        rows = await ExternalObjectRepository(session, workspace["workspace"].id).list_by_type(
            "plane_task"
        )
    assert len([row for row in rows if row.external_id == "plane-task-001"]) == 1


@pytest.mark.contract
async def test_plane_webhook_failure_backoff_then_retry(
    client, workspace, fixed_clock
) -> None:
    bad = {
        "event_id": "evt-bad-1",
        "object_type": "plane_task",
        "action": "updated",
        "payload": {"title": "缺少对象 ID 的脏载荷"},
    }
    ack = await _post_webhook(client, **bad)
    assert ack["status"] == "failed"
    assert ack["attempts"] == 1
    assert ack["last_error"]
    assert ack["next_retry_at"] is not None

    # 退避未到期：重试接口不应挑到它。
    early = (await client.post("/api/v1/webhooks/plane/retry")).json()["data"]
    assert early["retried"] == 0

    fixed_clock.advance(seconds=5)
    later = (await client.post("/api/v1/webhooks/plane/retry")).json()["data"]
    assert later["retried"] == 1
    assert later["failed"] == 1
    assert later["event_ids"]

    async with session_scope() as session:
        event = await WebhookEventRepository(session, workspace["workspace"].id).by_dedup_key(
            dedup_key_for("evt-bad-1")
        )
    assert event is not None
    assert event.attempts == 2, "重试失败要把 attempts 累加"
    assert event.status == "failed"
    assert event.next_retry_at is not None, "第 2 次失败后仍要排下一次重试（30s 档）"


@pytest.mark.contract
async def test_plane_webhook_dead_letter_after_max_attempts(client, workspace, fixed_clock) -> None:
    bad = {
        "event_id": "evt-dead-1",
        "object_type": "plane_project",
        "action": "updated",
        "payload": {"name": "缺对象 ID"},
    }
    await _post_webhook(client, **bad)
    for _ in range(4):
        fixed_clock.advance(hours=1)
        await client.post("/api/v1/webhooks/plane/retry")

    fixed_clock.advance(hours=1)
    after = (await client.post("/api/v1/webhooks/plane/retry")).json()["data"]
    assert after["retried"] == 0, "进死信后不再重试"
    assert after["dead_lettered"] == 0


@pytest.mark.contract
async def test_plane_sync_upsert_is_idempotent(client, workspace) -> None:
    ws_id = workspace["workspace"].id
    async with session_scope() as session:
        objects = ExternalObjectRepository(session, ws_id)
        await objects.put(
            connector_id=None,
            object_type="plane_project",
            external_id="plane-project-bf",
            external_key="plane:project:plane-project-bf",
            raw_payload={"name": "Beaconfire", "identifier": "BF", "status": "active"},
        )
        await objects.put(
            connector_id=None,
            object_type="plane_task",
            external_id="plane-task-777",
            external_key="plane:task:plane-task-777",
            raw_payload={
                "title": "同步对账",
                "status": "todo",
                "project_external_id": "plane-project-bf",
            },
        )

    first = (await client.post("/api/v1/plane/sync", json={})).json()["data"]
    second = (await client.post("/api/v1/plane/sync", json={})).json()["data"]
    assert (first["projects_synced"], first["tasks_synced"]) == (1, 1)
    assert (first["created"], first["updated"]) == (0, 2), first
    assert (second["created"], second["updated"]) == (0, 2), "重复同步只能更新、不能新增"

    async with session_scope() as session:
        rows = await ExternalObjectRepository(session, ws_id).list_by_type("plane_task")
    assert len([row for row in rows if row.external_id == "plane-task-777"]) == 1

    filtered = (
        await client.post("/api/v1/plane/sync", json={"project_external_id": "plane-project-none"})
    ).json()["data"]
    assert filtered["projects_synced"] == 0 and filtered["tasks_synced"] == 0


@pytest.mark.contract
async def test_connectors_endpoint_reflects_adapter(client, workspace) -> None:
    assert (await client.get("/api/v1/connectors")).json()["data"] == [], "不预置连接器"

    ws_id = workspace["workspace"].id
    async with session_scope() as session:
        await ConnectorRepository(session, ws_id).insert(
            Connector(provider="plane", base_url="local://plane", status="active",
                      config={"mode": "local"})
        )

    rows = (await client.get("/api/v1/connectors")).json()["data"]
    assert [row["provider"] for row in rows] == ["plane"]
    assert rows[0]["status"] == "active"
    assert rows[0]["workspace_id"] == str(ws_id)


@pytest.mark.contract
async def test_plane_webhook_upserts_external_object(client, workspace) -> None:
    """Webhook 消费成功后应把快照写进 `integration.external_objects`。"""
    await _post_webhook(
        client,
        event_id="evt-dup-check",
        object_type="task",
        action="updated",
        payload={"id": "plane-task-900", "title": "缩写对象类型也可用", "status": "in_progress"},
    )
    async with session_scope() as session:
        row = await ExternalObjectRepository(session, workspace["workspace"].id).by_external_id(
            "plane_task", "plane-task-900"
        )
    assert isinstance(row, ExternalObject)
    assert row.sync_status == "synced"
    assert (row.raw_payload or {})["title"] == "缩写对象类型也可用"

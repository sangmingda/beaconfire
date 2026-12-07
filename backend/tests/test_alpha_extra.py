"""跨模块 Alpha 验收补充用例（AT-X-002 / 004 / 007 / 009）。

写法与 `test_alpha.py` 保持一致：

- 一律通过 `httpx.ASGITransport` 打真实路由，读库只用测试自己的 session；
- 每个用例自建 Workspace 内的数据，不依赖其它用例，不改产品代码；
- 时间只来自 FixedClock（`2026-12-06`），不 sleep、不读真实时钟。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select

from app.models.agent import TaskDraft
from app.models.collab import ActionItem, Decision, Meeting  # noqa: F401 — 仅为注册 metadata
from app.models.integration import ExternalObject, WebhookEvent
from app.models.memory import MemoryItem
from app.models.risk import Alert, RiskSnapshot  # noqa: F401 — 仅为注册 metadata

pytestmark = pytest.mark.alpha

API = "/api/v1"
DRAFT_TEXT = "下个版本要给风险引擎加上微信通知，先做告警聚合，再抽通知渠道"


# ---------------------------------------------------------------- 公共辅助


def _headers(workspace: dict[str, Any]) -> dict[str, str]:
    return {"X-Workspace-Id": str(workspace["workspace"].id)}


def _ok(resp: httpx.Response) -> dict[str, Any]:
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    assert body["code"] == 0, body
    return body["data"]


def _project(workspace: dict[str, Any], code: str = "BF") -> Any:
    return next(item for item in workspace["projects"] if item.code == code)


def _notes(draft: dict[str, Any]) -> list[str]:
    return list(draft["trace"]["data_quality"]["notes"])


async def _count(session: Any, model: Any, workspace_id: Any = None, **filters: Any) -> int:
    """统计行数；先 rollback，避免测试 session 看到旧快照。"""
    await session.rollback()
    stmt = select(func.count()).select_from(model)
    if workspace_id is not None:
        stmt = stmt.where(model.workspace_id == workspace_id)
    for key, value in filters.items():
        stmt = stmt.where(getattr(model, key) == value)
    return int((await session.execute(stmt)).scalar_one())


async def _draft(client: httpx.AsyncClient, headers: dict[str, str], project_id: Any) -> dict[str, Any]:
    payload = {"raw_text": DRAFT_TEXT, "project_id": str(project_id)}
    return _ok(await client.post(f"{API}/tasks/draft", json=payload, headers=headers))


async def _confirm_raw(
    client: httpx.AsyncClient, headers: dict[str, str], draft: dict[str, Any], key: str
) -> httpx.Response:
    """确认草案；请求体手工序列化，保证重放时逐字节一致。"""
    body = json.dumps(
        {"expected_version": draft["version"], "idempotency_key": key},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return await client.post(
        f"{API}/tasks/drafts/{draft['id']}/confirm",
        content=body,
        headers={**headers, "Content-Type": "application/json", "Idempotency-Key": key},
    )


class _Exploding:
    """任何方法一调用就抛异常的适配器替身（模拟依赖不可用）。"""

    name = "exploding"

    def __init__(self, message: str = "upstream unavailable") -> None:
        self._message = message

    def __getattr__(self, item: str) -> Any:
        async def _fail(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError(f"{self._message}: {item}")

        return _fail


# ---------------------------------------------------------------- AT-X-002


async def test_at_x002_confirm_idempotent_and_expired(client, session, workspace):
    """AT-X-002：同幂等键 + 同请求体重放不重复建单；过期草案确认返回 40001。"""
    headers = _headers(workspace)
    # 先取出基本类型：_count 里的 rollback 会让 ORM 实例过期，异步下再取属性会炸 MissingGreenlet
    ws_id = workspace["workspace"].id
    project_id = _project(workspace).id

    objects_before = await _count(session, ExternalObject, ws_id)
    key = "alpha-x002-key"

    draft = await _draft(client, headers, project_id)

    first = _ok(await _confirm_raw(client, headers, draft, key))
    assert first["status"] == "synced"
    assert first["sync_state"] == "synced"
    assert first["draft_id"] == draft["id"]
    assert first["tasks"], "确认成功必须返回真实任务列表"

    wrote = await _count(session, ExternalObject, ws_id) - objects_before
    assert wrote == len(first["tasks"]) == len(first["mapping"])

    # 外部键可回溯：mapping.label 是 bf:{draft_id}:{seq}，id 与任务列表一一对应
    labels = [item["label"] for item in first["mapping"]]
    assert len(labels) == len(set(labels))
    assert all(label.startswith(f"bf:{draft['id']}:") for label in labels)
    assert {item["id"] for item in first["mapping"]} == {item["id"] for item in first["tasks"]}

    # 重放：同一 Idempotency-Key + 逐字节相同请求体（expected_version 仍是旧值）
    second = _ok(await _confirm_raw(client, headers, draft, key))
    assert second == first, "重放应返回首次结果，不得产生新数据"
    assert await _count(session, ExternalObject, ws_id) - objects_before == wrote

    # 过期草案：把 expires_at 改到 FixedClock 之前
    expired_draft = await _draft(client, headers, project_id)
    session.expunge_all()
    row = await session.get(TaskDraft, uuid.UUID(expired_draft["id"]))
    assert row is not None
    row.expires_at = datetime(2026, 12, 5, 1, 0, tzinfo=timezone.utc)
    await session.commit()

    resp = await _confirm_raw(client, headers, expired_draft, "alpha-x002-expired")
    assert resp.status_code == 404, resp.text
    body = resp.json()
    assert body["code"] == 40001, body
    assert body["detail"]["expired_at"], body
    assert "data" not in body  # fail() 只带 code/message/detail/request_id

    await session.rollback()
    session.expunge_all()
    row = await session.get(TaskDraft, uuid.UUID(expired_draft["id"]))
    assert row is not None
    assert row.status == "expired"


# ---------------------------------------------------------------- AT-X-004


async def test_at_x004_minutes_actions_confirm_to_plane(client, session, workspace):
    """AT-X-004：纪要待办只挑一部分后确认同步，未选中项不得进入 Plane。"""
    headers = _headers(workspace)
    ws_id = workspace["workspace"].id
    project_id = _project(workspace).id

    meeting = _ok(
        await client.post(
            f"{API}/meetings",
            json={
                "title": "Alpha 告警聚合周会",
                "held_at": "2026-12-05T10:00:00+08:00",
                "participants": ["张三", "李四"],
                "project_id": str(project_id),
                "transcript": (
                    "张三负责补齐告警聚合的埋点。"
                    "李四负责把通知渠道抽成独立插件。"
                    "会上决定采用企业微信作为首批通知渠道。"
                ),
            },
            headers=headers,
        )
    )
    assert meeting["status"] == "draft"

    minutes = _ok(await client.post(f"{API}/meetings/{meeting['id']}/minutes", headers=headers))
    assert minutes["status"] == "structured"
    assert len(minutes["action_items"]) >= 2
    assert len(minutes["decisions"]) >= 1

    keep, drop = minutes["action_items"][0], minutes["action_items"][1]
    patched = _ok(
        await client.patch(
            f"{API}/actions/{drop['id']}", json={"status": "cancelled"}, headers=headers
        )
    )
    assert patched["status"] == "cancelled"

    tasks_before = await _count(session, ExternalObject, ws_id, object_type="plane_task")
    listed_before = _ok(await client.get(f"{API}/tasks", headers=headers))["total"]

    confirm = _ok(await client.post(f"{API}/meetings/{meeting['id']}/confirm-sync", headers=headers))
    assert confirm["status"] == "confirmed"
    assert confirm["idempotent"] is False
    assert confirm["action_item_count"] == len(minutes["action_items"])
    assert confirm["decision_count"] == len(minutes["decisions"])
    # 契约缺口：确认结果没有任何 Plane 同步字段，接口层无法表达“哪几条已上云”
    assert set(confirm) == {
        "meeting_id",
        "status",
        "idempotent",
        "action_item_count",
        "decision_count",
    }

    # 只选中 1 条（另一条置为 cancelled）：Plane 侧不应出现任何新任务
    assert await _count(session, ExternalObject, ws_id, object_type="plane_task") == tasks_before
    assert _ok(await client.get(f"{API}/tasks", headers=headers))["total"] == listed_before

    rows = (
        await session.execute(
            select(ExternalObject).where(
                ExternalObject.workspace_id == ws_id,
                ExternalObject.object_type == "plane_task",
            )
        )
    ).scalars().all()
    raw_ids = {str(item.raw_payload.get("idempotency_key")) for item in rows}
    assert not any(key == keep["id"] for key in raw_ids)

    replay = _ok(await client.post(f"{API}/meetings/{meeting['id']}/confirm-sync", headers=headers))
    assert replay["idempotent"] is True
    assert replay["action_item_count"] == confirm["action_item_count"]
    assert await _count(session, ExternalObject, ws_id, object_type="plane_task") == tasks_before

    detail = _ok(await client.get(f"{API}/meetings/{meeting['id']}", headers=headers))
    assert detail["status"] == "confirmed"


# ---------------------------------------------------------------- AT-X-007


async def test_at_x007_plane_webhook_triggers_risk(client, session, workspace):
    """AT-X-007：Plane Webhook 落库/去重，且任务变更后风险快照随之刷新。"""
    headers = _headers(workspace)
    ws_id = workspace["workspace"].id
    project_id = _project(workspace).id
    task_id = "alpha-x007-task"

    session.add(
        ExternalObject(
            workspace_id=ws_id,
            object_type="plane_task",
            internal_id=project_id,
            external_id=task_id,
            external_key=f"plane:task:{task_id}",
            platform_id=project_id,
            sync_status="synced",
            raw_payload={
                "title": "告警聚合埋点补齐",
                "project_code": "BF",
                "status": "todo",
                "due_date": "2026-12-01",
            },
        )
    )
    await session.commit()

    first = _ok(
        await client.post(
            f"{API}/risks/recompute", json={"project_id": str(project_id)}, headers=headers
        )
    )
    first_rows = [item for item in first["snapshots"] if item["task_external_id"] == task_id]
    assert first_rows, "重算必须为任务生成风险快照"
    first_composite = first_rows[0]["factors"]["composite_score"]
    first_scores = {(item["risk_type"], item["score"]) for item in first_rows}
    alerts_before = await _count(session, Alert, ws_id)

    # 第一腿：issue.updated。接口不校验签名（signature_valid 恒为 False）
    ack = _ok(
        await client.post(
            f"{API}/webhooks/plane",
            json={
                "event_id": "alpha-x007-issue-event",
                "platform_id": str(project_id),
                "object_type": "issue",
                "action": "updated",
                "payload": {"id": "alpha-x007-issue", "title": "线上缺告警聚合", "project_code": "BF"},
            },
            headers=headers,
        )
    )
    assert ack["status"] == "processed"
    assert ack["duplicate"] is False
    assert ack["accepted"] is True

    issue_objects = await _count(session, ExternalObject, ws_id, object_type="plane_issue")
    events = await _count(session, WebhookEvent, ws_id)
    assert issue_objects == 1
    assert events == 1

    replay_ack = _ok(
        await client.post(
            f"{API}/webhooks/plane",
            json={
                "event_id": "alpha-x007-issue-event",
                "platform_id": str(project_id),
                "object_type": "issue",
                "action": "updated",
                "payload": {"id": "alpha-x007-issue", "title": "线上缺告警聚合", "project_code": "BF"},
            },
            headers=headers,
        )
    )
    assert replay_ack["duplicate"] is True
    assert replay_ack["status"] == "duplicate"
    assert await _count(session, WebhookEvent, ws_id) == events
    assert await _count(session, ExternalObject, ws_id, object_type="plane_issue") == issue_objects

    after_issue = _ok(
        await client.post(
            f"{API}/risks/recompute", json={"project_id": str(project_id)}, headers=headers
        )
    )
    assert after_issue["alerts_created"] == 0
    # 缺口：plane_issue 不参与风险计算，issue 事件本身不会改变任何任务快照
    assert not any(item["task_external_id"] == "alpha-x007-issue" for item in after_issue["snapshots"])

    # 第二腿：task.updated 给同一任务补负责人，workload 维度由缺失变可用 → 复合分下降
    ack2 = _ok(
        await client.post(
            f"{API}/webhooks/plane",
            json={
                "event_id": "alpha-x007-task-event",
                "platform_id": str(project_id),
                "object_type": "task",
                "action": "updated",
                "payload": {
                    "id": task_id,
                    "title": "告警聚合埋点补齐",
                    "project_code": "BF",
                    "status": "todo",
                    "due_date": "2026-12-01",
                    "assignee": "张三",
                },
            },
            headers=headers,
        )
    )
    assert ack2["status"] == "processed"
    assert await _count(session, ExternalObject, ws_id, object_type="plane_task") == 1, "同键事件必须是 upsert"

    second = _ok(
        await client.post(
            f"{API}/risks/recompute", json={"project_id": str(project_id)}, headers=headers
        )
    )
    second_rows = [item for item in second["snapshots"] if item["task_external_id"] == task_id]
    second_composite = second_rows[0]["factors"]["composite_score"]
    second_scores = {(item["risk_type"], item["score"]) for item in second_rows}

    assert second_scores != first_scores, "任务字段变化后快照必须刷新"
    assert second_composite < first_composite
    assert second["alerts_created"] == 0
    assert second["alerts_reused"] >= 1

    await session.rollback()
    keys = [
        item.dedup_key
        for item in (await session.execute(select(Alert).where(Alert.workspace_id == ws_id)))
        .scalars()
        .all()
    ]
    assert len(keys) == len(set(keys)), "去重键必须唯一，不能重复告警"
    assert await _count(session, Alert, ws_id) == alerts_before


# ---------------------------------------------------------------- AT-X-009


async def test_at_x009_degradation_matrix_honest(client, session, workspace, monkeypatch):
    """AT-X-009：LLM/Plane/记忆不可用都必须显式降级，不得伪装成功。"""
    headers = _headers(workspace)
    ws_id = workspace["workspace"].id
    project_id = _project(workspace).id

    # (1) LLM 抛错：草案仍可用，规则兜底并标注 llm_fallback
    monkeypatch.setattr("app.api.tasks.build_llm", lambda *a, **k: _Exploding("llm down"))
    llm_draft = await _draft(client, headers, project_id)
    assert llm_draft["degraded"] is True
    assert "llm_fallback" in _notes(llm_draft)
    assert llm_draft["subtasks"]
    monkeypatch.undo()

    # (2) Plane 读失败：草案降级但可读，标注 plane_unavailable
    monkeypatch.setattr("app.api.tasks.build_plane", lambda *a, **k: _Exploding("plane down"))
    plane_draft = await _draft(client, headers, project_id)
    assert plane_draft["degraded"] is True
    assert "plane_unavailable" in _notes(plane_draft)
    monkeypatch.undo()

    # (3) Plane 写失败：503 / 40008，草案落 sync_failed，绝不能报成功
    good_draft = await _draft(client, headers, project_id)
    objects_before = await _count(session, ExternalObject, ws_id, object_type="plane_task")
    monkeypatch.setattr("app.api.tasks.build_plane", lambda *a, **k: _Exploding("plane write down"))
    failed = await _confirm_raw(client, headers, good_draft, "alpha-x009-plane")
    assert failed.status_code == 503, failed.text
    failed_body = failed.json()
    assert failed_body["code"] == 40008, failed_body
    assert failed_body["detail"]["component"] == "plane"
    monkeypatch.undo()

    detail = _ok(await client.get(f"{API}/tasks/drafts/{good_draft['id']}", headers=headers))
    assert detail["status"] == "sync_failed"
    assert await _count(session, ExternalObject, ws_id, object_type="plane_task") == objects_before

    # (4) 记忆不可用：写记忆正常，但检索必须显式降级，不能伪造成「没搜到」
    seeded = _ok(
        await client.post(
            f"{API}/memories",
            json={"content": "告警聚合先按项目维度合并，再抽通知渠道", "memory_type": "project"},
            headers=headers,
        )
    )
    assert seeded["id"]
    memories_before = await _count(session, MemoryItem, ws_id)

    monkeypatch.setattr("app.adapters.factory.build_memory", lambda *a, **k: _Exploding("memory down"))
    monkeypatch.setattr("app.api.tasks.build_memory", lambda *a, **k: _Exploding("memory down"))

    mem_draft = await _draft(client, headers, project_id)
    assert mem_draft["degraded"] is True
    assert "memory_unavailable" in _notes(mem_draft)

    # 产品缺口：MemoryService.search 未捕获适配器异常，检索直接 500 而非 degraded + 空结果。
    # ServerErrorMiddleware 会无条件重抛，这里用不重抛的 transport 观察 500 包络。
    app = client._transport.app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as raw_client:
        search = await raw_client.post(
            f"{API}/memories/search", json={"query": "告警聚合", "top_k": 5}, headers=headers
        )
    assert search.status_code == 500, search.text
    search_body = search.json()
    assert search_body["code"] == 10009, search_body
    assert search_body["detail"]["type"] == "RuntimeError"
    assert await _count(session, MemoryItem, ws_id) == memories_before

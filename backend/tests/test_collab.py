"""M06 协作域（会议纪要与协同）接口测试（docs/23 §23.8）。

覆盖：创建 → 结构化 → 确认主流程、LLM 失败降级仍可用、责任人无法解析、
非法待办状态 10001、重复确认幂等、跨 Workspace / 不存在的 404、决策状态机、
同一原文两次结构化结果一致。
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.adapters.protocols import LLMResult

TRANSCRIPT = (
    "演示用户负责补齐 M06 接口文档，下周完成。\n"
    "决定统一使用 envelope.ok 作为返回结构。\n"
    "张三跟进待办状态流转，下周四前给出方案。\n"
)


def _headers(workspace: dict[str, Any]) -> dict[str, str]:
    return {"X-Workspace-Id": str(workspace["workspace"].id)}


def _ok(resp: Any) -> dict[str, Any]:
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["code"] == 0, body
    return body["data"]


async def _new_meeting(client: Any, headers: dict[str, str], **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"title": "M06 周会", "participants": ["演示用户"], "transcript": TRANSCRIPT}
    body.update(overrides)
    return _ok(await client.post("/api/v1/meetings", json=body, headers=headers))


async def _structure(client: Any, headers: dict[str, str], meeting_id: str) -> dict[str, Any]:
    return _ok(await client.post(f"/api/v1/meetings/{meeting_id}/minutes", headers=headers))


async def test_meeting_lifecycle_creates_structures_and_confirms(
    client: Any, workspace: dict[str, Any]
) -> None:
    headers = _headers(workspace)
    meeting = await _new_meeting(client, headers)
    assert meeting["status"] == "draft"
    assert meeting["held_at"] is not None

    structured = await _structure(client, headers, meeting["id"])
    assert structured["status"] == "structured"
    assert structured["data_quality"] == "ok"
    assert structured["summary"]
    assert len(structured["action_items"]) >= 2
    assert len(structured["decisions"]) >= 1
    # 演示用户是本空间成员 → 解析成 owner_id；张三不是成员 → 记入 unresolved_owners
    assert any(item["owner_id"] == str(workspace["user"].id) for item in structured["action_items"])
    assert "张三" in structured["unresolved_owners"]
    assert all(item["owner_id"] is None for item in structured["action_items"] if item["title"].startswith("张三"))

    detail = _ok(await client.get(f"/api/v1/meetings/{meeting['id']}", headers=headers))
    assert detail["status"] == "structured"
    assert detail["action_item_count"] == len(structured["action_items"])
    # 原文按输入落库；DTO 统一 str_strip_whitespace，读出来去掉首尾空白
    assert detail["transcript"].strip() == TRANSCRIPT.strip()

    confirmed = _ok(await client.post(f"/api/v1/meetings/{meeting['id']}/confirm-sync", headers=headers))
    assert confirmed["status"] == "confirmed"
    assert confirmed["idempotent"] is False
    listed = _ok(await client.get("/api/v1/meetings?status=confirmed", headers=headers))
    assert listed["total"] == 1
    actions = _ok(await client.get(f"/api/v1/actions?owner_id={workspace['user'].id}", headers=headers))
    assert actions["total"] >= 1
    decisions = _ok(await client.get(f"/api/v1/decisions?meeting_id={meeting['id']}", headers=headers))
    assert decisions["total"] == len(structured["decisions"])


async def test_structure_is_deterministic(client: Any, workspace: dict[str, Any]) -> None:
    headers = _headers(workspace)
    first = await _new_meeting(client, headers, title="同一原文-A")
    second = await _new_meeting(client, headers, title="同一原文-B")
    a1 = await _structure(client, headers, first["id"])
    b1 = await _structure(client, headers, second["id"])
    a2 = await _structure(client, headers, first["id"])
    assert [i["title"] for i in a1["action_items"]] == [i["title"] for i in b1["action_items"]]
    assert [i["statement"] for i in a1["decisions"]] == [i["statement"] for i in b1["decisions"]]
    assert [i["title"] for i in a1["action_items"]] == [i["title"] for i in a2["action_items"]]
    assert a1["summary"] == b1["summary"]
    assert a1["action_items"][0]["due_date"] == b1["action_items"][0]["due_date"]


async def test_structure_degrades_without_500(
    client: Any, workspace: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _headers(workspace)

    class _Raising:
        name = "raising"

        async def complete(self, **kwargs: Any) -> LLMResult:
            raise RuntimeError("upstream timeout")

    monkeypatch.setattr("app.adapters.factory.build_llm", lambda settings: _Raising())
    meeting = await _new_meeting(client, headers)
    degraded = await _structure(client, headers, meeting["id"])
    assert degraded["degraded"] is True
    assert degraded["status"] == "structured"
    assert degraded["action_items"] and degraded["decisions"]
    assert "降级" in (degraded["reason"] or "")

    class _Garbage:
        name = "garbage"

        async def complete(self, **kwargs: Any) -> LLMResult:
            return LLMResult(text="not json at all", data=None, model="stub")

    monkeypatch.setattr("app.adapters.factory.build_llm", lambda settings: _Garbage())
    other = await _new_meeting(client, headers, title="模型乱回")
    unparsed = await _structure(client, headers, other["id"])
    assert unparsed["degraded"] is True
    assert unparsed["action_items"]
    detail = _ok(await client.get(f"/api/v1/meetings/{other['id']}", headers=headers))
    assert detail["action_item_count"] == len(unparsed["action_items"])


async def test_structure_insufficient_transcript_keeps_draft(
    client: Any, workspace: dict[str, Any]
) -> None:
    headers = _headers(workspace)
    meeting = await _new_meeting(client, headers, title="空记录", transcript="")
    result = await _structure(client, headers, meeting["id"])
    assert result["data_quality"] == "insufficient"
    assert result["status"] == "draft"
    assert result["reason"]
    assert result["action_items"] == [] and result["decisions"] == []
    detail = _ok(await client.get(f"/api/v1/meetings/{meeting['id']}", headers=headers))
    assert detail["status"] == "draft"
    assert detail["action_item_count"] == 0


async def test_invalid_action_status_returns_10001(client: Any, workspace: dict[str, Any]) -> None:
    headers = _headers(workspace)
    meeting = await _new_meeting(client, headers)
    structured = await _structure(client, headers, meeting["id"])
    action_id = structured["action_items"][0]["id"]

    bad = await client.patch(f"/api/v1/actions/{action_id}", json={"status": "blocked"}, headers=headers)
    assert bad.status_code == 422, bad.text
    assert bad.json()["code"] == 10001
    assert bad.json()["detail"]["allowed"]

    good = await client.patch(f"/api/v1/actions/{action_id}", json={"status": "in_progress"}, headers=headers)
    assert _ok(good)["status"] == "in_progress"


async def test_confirm_requires_structure_and_is_idempotent(
    client: Any, workspace: dict[str, Any]
) -> None:
    headers = _headers(workspace)
    meeting = await _new_meeting(client, headers)
    early = await client.post(f"/api/v1/meetings/{meeting['id']}/confirm-sync", headers=headers)
    assert early.status_code == 409, early.text
    assert early.json()["code"] != 0

    await _structure(client, headers, meeting["id"])
    first = _ok(await client.post(f"/api/v1/meetings/{meeting['id']}/confirm-sync", headers=headers))
    again = _ok(await client.post(f"/api/v1/meetings/{meeting['id']}/confirm-sync", headers=headers))
    assert first["idempotent"] is False and again["idempotent"] is True
    assert first["action_item_count"] == again["action_item_count"]
    assert again["status"] == "confirmed"


async def test_cross_workspace_and_missing_meeting_return_404(
    client: Any, workspace: dict[str, Any], session: Any
) -> None:
    from app.models.core import User, Workspace, WorkspaceMember

    headers = _headers(workspace)
    meeting = await _new_meeting(client, headers)

    owner = User(email="other@example.com", display_name="其他用户")
    session.add(owner)
    await session.flush()
    other_ws = Workspace(name="另一个空间", slug="other-space", owner_id=owner.id)
    session.add(other_ws)
    await session.flush()
    session.add(WorkspaceMember(workspace_id=other_ws.id, user_id=owner.id, role="owner", is_default=True))
    await session.commit()

    foreign = {"X-Workspace-Id": str(other_ws.id)}
    assert (await client.get(f"/api/v1/meetings/{meeting['id']}", headers=foreign)).status_code == 404
    assert (await client.get(f"/api/v1/meetings/{uuid.uuid4()}", headers=headers)).status_code == 404
    assert (await client.post(f"/api/v1/meetings/{uuid.uuid4()}/minutes", headers=headers)).status_code == 404
    listed = _ok(await client.get("/api/v1/meetings", headers=foreign))
    assert listed["total"] == 0


async def test_decision_state_machine(client: Any, workspace: dict[str, Any]) -> None:
    headers = _headers(workspace)
    proposed = _ok(await client.post("/api/v1/decisions", json={"statement": "先按现状冻结"}, headers=headers))
    assert proposed["status"] == "proposed" and proposed["decided_at"] is None

    skip = await client.patch(
        f"/api/v1/decisions/{proposed['id']}", json={"status": "superseded"}, headers=headers
    )
    assert skip.status_code == 409, skip.text
    assert skip.json()["code"] != 0

    confirmed = await client.patch(
        f"/api/v1/decisions/{proposed['id']}", json={"status": "confirmed"}, headers=headers
    )
    data = _ok(confirmed)
    assert data["status"] == "confirmed" and data["decided_at"] is not None

    superseded = _ok(
        await client.patch(
            f"/api/v1/decisions/{proposed['id']}", json={"status": "superseded"}, headers=headers
        )
    )
    assert superseded["status"] == "superseded"
    frozen = await client.patch(
        f"/api/v1/decisions/{proposed['id']}", json={"status": "confirmed"}, headers=headers
    )
    assert frozen.status_code == 409, frozen.text

    missing = await client.post(
        "/api/v1/decisions",
        json={"statement": "挂到不存在的会议", "meeting_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert missing.status_code == 404, missing.text
    invalid = await client.post("/api/v1/decisions", json={"statement": "状态非法", "status": "whatever"}, headers=headers)
    assert invalid.status_code == 422 and invalid.json()["code"] == 10001

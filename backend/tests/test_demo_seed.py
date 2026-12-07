"""演示种子与协作接口一致性（docs/27 §27.3、docs/19 `collab.meetings`）。

回归背景：种子曾把 `participants` 写成 `[{name,role}]`，而 `MeetingDTO.participants`
按 docs/26 §26.2 是 `string[]`，导致 `GET /meetings` 在演示库上直接 500。
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def _payload(response) -> dict:
    body = response.json()
    assert body["code"] == 0, body
    return body["data"]


async def test_seed_meeting_participants_are_strings(session: object) -> None:
    from app.demo.seed import seed

    result = await seed(session)  # type: ignore[arg-type]
    assert result["created"] is True
    assert result["tasks"] >= 1

    from sqlalchemy import select

    from app.models.collab import Meeting

    rows = (await session.execute(select(Meeting))).scalars().all()  # type: ignore[attr-defined]
    assert rows
    for meeting in rows:
        assert meeting.participants, "种子会议必须有参会人"
        assert all(isinstance(name, str) for name in meeting.participants), meeting.participants


async def test_meetings_list_after_seed(session: object, client: object) -> None:
    from app.demo.seed import seed

    await seed(session)  # type: ignore[arg-type]

    data = await _payload(await client.get("/api/v1/meetings"))  # type: ignore[attr-defined]
    items = data["items"]
    assert items, "种子后应有会议"
    for item in items:
        assert all(isinstance(name, str) for name in item["participants"])

    meeting_id = items[0]["id"]
    detail = await _payload(await client.get(f"/api/v1/meetings/{meeting_id}"))  # type: ignore[attr-defined]
    assert detail["id"] == meeting_id

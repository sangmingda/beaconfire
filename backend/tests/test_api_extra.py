"""追加式接口契约测试（docs/26 前端契约缺口 → `app/api/extra.py`）。

覆盖 5 个新端点各一条 + 1 条跨 Workspace 隔离用例：
1. `GET /dashboard/risks`：空库时声明数据不足，有快照时按项目取最新、等级过滤、分数倒序；
2. `GET /milestones`：数据不足而非空列表；
3. `GET /tasks/drafts`：分页、`status` 过滤、非法状态 422；
4. `POST /dashboard/query`：与 GET 共用同一套问答逻辑，空串仍是 30001；
5. `POST /alerts/{alert_id}/ack`：复用 PATCH 的 resolved 语义，重复 ack 幂等返 200；
6. 跨 Workspace：别的空间的风险快照不入榜，别的空间的预警 ack 一律 404。
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from app import models  # noqa: F401  确保模型全部注册
from app.models.core import Workspace
from app.models.risk import Alert, RiskSnapshot
from tests.conftest import FIXED_NOW

API = "/api/v1"
DRAFT_TEXT = "下个版本要给风险引擎加上微信通知，先做告警聚合，再抽通知渠道"
SAFE_QUERY = "现在有哪些逾期任务？"


def _headers(workspace: dict[str, Any]) -> dict[str, str]:
    return {"X-Workspace-Id": str(workspace["workspace"].id)}


def _ok(resp: Any) -> dict[str, Any]:
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    assert body["code"] == 0, body
    return body["data"]


def _snapshot(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    score: str,
    level: str,
    computed_at: Any = FIXED_NOW,
    factors: dict[str, Any] | None = None,
) -> RiskSnapshot:
    return RiskSnapshot(
        workspace_id=workspace_id,
        project_id=project_id,
        task_external_id=f"BF-{uuid.uuid4().hex[:6]}",
        risk_type="schedule",
        score=Decimal(score),
        level=level,
        algorithm_version="risk-score/v1",
        factors=factors or {},
        sources=[],
        computed_at=computed_at,
    )


def _alert(workspace_id: uuid.UUID, project_id: uuid.UUID, *, title: str = "排期风险") -> Alert:
    return Alert(
        workspace_id=workspace_id,
        project_id=project_id,
        dedup_key=f"BF:schedule:2026-12-06:{uuid.uuid4().hex[:6]}",
        level="high",
        title=title,
        detail="原始描述",
        status="open",
    )


# ---------------------------------------------------------------- 1. 风险榜


@pytest.mark.contract
async def test_dashboard_risks_latest_per_project(client: Any, session: Any, workspace: dict[str, Any]) -> None:
    """每项目只取最新快照；无快照时 `insufficient=true`，不拿空列表冒充「没有风险」。"""
    headers = _headers(workspace)
    ws, (p1, p2) = workspace["workspace"], workspace["projects"]

    empty = _ok(await client.get(f"{API}/dashboard/risks", headers=headers))
    assert empty["items"] == [] and empty["total"] == 0
    assert empty["data_quality"]["insufficient"] is True
    assert "risk_snapshot_empty" in empty["data_quality"]["missing"]

    session.add_all(
        [
            _snapshot(ws.id, p1.id, score="30.0", level="low", computed_at=FIXED_NOW - timedelta(days=2)),
            _snapshot(ws.id, p1.id, score="82.0", level="critical"),
            _snapshot(ws.id, p2.id, score="55.0", level="medium"),
            _alert(ws.id, p1.id),
        ]
    )
    await session.commit()

    data = _ok(await client.get(f"{API}/dashboard/risks", headers=headers))
    assert data["total"] == 2  # p1 的两条快照只取最新那条
    first, second = data["items"]
    assert first["project_name"] == "烽火台平台"
    assert first["project_code"] == "BF"
    assert first["level"] == "Critical"  # 对外首字母大写，与 GET /risks 一致
    assert first["score"] == 82.0
    assert first["open_alerts"] == 1
    assert first["risk_id"] == first["snapshot_id"] == first["id"]
    assert second["project_code"] == "OPS" and second["open_alerts"] == 0
    assert data["data_quality"]["insufficient"] is False

    only_high = _ok(await client.get(f"{API}/dashboard/risks?level=critical&limit=1", headers=headers))
    assert only_high["total"] == 1 and only_high["items"][0]["project_code"] == "BF"

    assert (await client.get(f"{API}/dashboard/risks?level=bogus", headers=headers)).status_code == 422


# ---------------------------------------------------------------- 2. 里程碑


@pytest.mark.contract
async def test_milestones_report_insufficient_not_empty(client: Any, workspace: dict[str, Any]) -> None:
    """里程碑数据源未接入：返回空列表 + 数据不足标记，语义是「数据不足」而非「没有里程碑」。"""
    headers = _headers(workspace)
    data = _ok(await client.get(f"{API}/milestones?limit=10", headers=headers))
    assert data["items"] == [] and data["total"] == 0
    assert data["data_quality"]["insufficient"] is True
    assert data["data_quality"]["level"] == "low"
    assert data["data_quality"]["missing"] == ["milestone_source_unavailable"]

    by_project = _ok(
        await client.get(f"{API}/milestones?project_id={workspace['projects'][0].id}", headers=headers)
    )
    assert by_project["data_quality"]["missing"] == ["milestone_source_unavailable"]


# ---------------------------------------------------------------- 3. 草案列表


@pytest.mark.contract
async def test_tasks_drafts_pagination_and_status_filter(
    client: Any, session: Any, workspace: dict[str, Any]
) -> None:
    """草案列表分页、`status` 过滤；非法状态走统一信封 10001，不落到 FastAPI 原生 422。"""
    headers = _headers(workspace)
    project_id = str(workspace["projects"][0].id)
    ids = []
    for _ in range(2):
        draft = _ok(
            await client.post(
                f"{API}/tasks/draft", json={"raw_text": DRAFT_TEXT, "project_id": project_id}, headers=headers
            )
        )
        ids.append(draft["id"])

    page1 = _ok(await client.get(f"{API}/tasks/drafts?page=1&page_size=1", headers=headers))
    assert page1["total"] == 2 and page1["page"] == 1 and page1["page_size"] == 1
    assert len(page1["items"]) == 1
    page2 = _ok(await client.get(f"{API}/tasks/drafts?page=2&page_size=1", headers=headers))
    assert page2["total"] == 2
    assert {page1["items"][0]["id"], page2["items"][0]["id"]} == set(ids)

    generated = _ok(await client.get(f"{API}/tasks/drafts?status=generated", headers=headers))
    assert generated["total"] == 2
    expired = _ok(await client.get(f"{API}/tasks/drafts?status=expired", headers=headers))
    assert expired["total"] == 0 and expired["items"] == []

    bad = await client.get(f"{API}/tasks/drafts?status=bogus", headers=headers)
    assert bad.status_code == 422
    assert bad.json()["code"] == 10001
    assert bad.json()["detail"]["field"] == "status"


# ---------------------------------------------------------------- 4. 问答 POST


@pytest.mark.contract
async def test_dashboard_query_post_matches_get(client: Any, workspace: dict[str, Any]) -> None:
    """POST 版只换传输层：与 GET 同一 intent、同一信封（不出现第二套问答实现）。"""
    headers = _headers(workspace)
    got = _ok(await client.get(f"{API}/dashboard/query?q={SAFE_QUERY}", headers=headers))
    posted = _ok(await client.post(f"{API}/dashboard/query", json={"query": SAFE_QUERY}, headers=headers))
    assert set(posted) == set(got)
    assert posted["intent"] == got["intent"] == "tasks_overdue"
    assert isinstance(posted["basis"], list) and isinstance(posted["sources"], list)

    unknown = _ok(await client.post(f"{API}/dashboard/query", json={"query": "今天晚饭吃什么？"}, headers=headers))
    assert unknown["intent"] is None
    assert "intent_unknown" in unknown["data_quality"]["missing"]

    bad = await client.post(f"{API}/dashboard/query", json={"query": ""}, headers=headers)
    assert bad.status_code == 422 and bad.json()["code"] == 30001


# ---------------------------------------------------------------- 5. 预警认领


@pytest.mark.contract
async def test_ack_alert_resolved_and_idempotent(client: Any, session: Any, workspace: dict[str, Any]) -> None:
    """ack 复用 PATCH 的 resolved 语义；对已 resolved 的预警再 ack 返回 200 同一对象，不是 409。"""
    headers = _headers(workspace)
    alert = _alert(workspace["workspace"].id, workspace["projects"][0].id)
    session.add(alert)
    await session.commit()
    alert_id = str(alert.id)

    first = _ok(await client.post(f"{API}/alerts/{alert_id}/ack", json={"note": "已认领"}, headers=headers))
    assert first["id"] == alert_id
    assert first["status"] == "resolved"
    assert first["resolved_at"] is not None
    assert "已认领" in (first["detail"] or "")

    again = await client.post(f"{API}/alerts/{alert_id}/ack", json={"note": None}, headers=headers)
    assert again.status_code == 200
    body = again.json()
    assert body["code"] == 0
    assert body["data"]["id"] == alert_id and body["data"]["status"] == "resolved"

    missing = await client.post(f"{API}/alerts/{uuid.uuid4()}/ack", json={}, headers=headers)
    assert missing.status_code == 404 and missing.json()["code"] == 10004


# ---------------------------------------------------------------- 6. 跨 Workspace


@pytest.mark.contract
async def test_extra_endpoints_are_workspace_scoped(client: Any, session: Any, workspace: dict[str, Any]) -> None:
    """别的空间的风险快照不进当前榜单，别的空间的预警 ack 一律 404（仓储已按 workspace 收口）。"""
    other = Workspace(
        name="其他空间", slug=f"other-{uuid.uuid4().hex[:6]}", owner_id=workspace["user"].id
    )
    session.add(other)
    await session.flush()
    project_id = workspace["projects"][0].id
    foreign_alert = _alert(other.id, project_id, title="外部告警")
    session.add_all(
        [
            _snapshot(other.id, project_id, score="91.0", level="critical"),
            foreign_alert,
        ]
    )
    await session.commit()

    mine = _ok(await client.get(f"{API}/dashboard/risks", headers=_headers(workspace)))
    assert mine["total"] == 0 and mine["items"] == []

    theirs = _ok(
        await client.get(f"{API}/dashboard/risks", headers={"X-Workspace-Id": str(other.id)})
    )
    assert theirs["total"] == 1 and theirs["items"][0]["score"] == 91.0

    denied = await client.post(f"{API}/alerts/{foreign_alert.id}/ack", json={}, headers=_headers(workspace))
    assert denied.status_code == 404 and denied.json()["code"] == 10004

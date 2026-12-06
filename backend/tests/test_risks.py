"""风险域测试：纯打分边界、等级阈值、主风险并列、重算幂等、接口 404/状态机（docs/22、docs/27）。"""
from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest

from app import models  # noqa: F401  确保模型全部注册
from app.models.core import Workspace
from app.models.integration import ExternalObject
from app.models.risk import RiskSnapshot
from app.services import risks as service
from tests.conftest import FIXED_NOW

TODAY = FIXED_NOW.date()


def body(response: object) -> dict:
    """断言信封 code=0 并取出 data。"""
    payload = response.json()  # type: ignore[attr-defined]
    assert payload["code"] == 0, payload
    return payload["data"]


def make_task(workspace_id: uuid.UUID, external_id: str, **raw: object) -> ExternalObject:
    """构造一条 plane_task 快照；未给出的字段不进 raw_payload（模拟数据缺失）。"""
    payload = {"title": f"任务{external_id}", "project_code": "BF", "status": "todo", **raw}
    payload = {key: value for key, value in payload.items() if value is not None}
    return ExternalObject(
        workspace_id=workspace_id,
        object_type="plane_task",
        internal_id=uuid.uuid4(),
        external_id=external_id,
        external_key=external_id,
        raw_payload=payload,
    )


@pytest.mark.unit
def test_round1_half_up_and_level_boundaries() -> None:
    """Decimal 半进位到 1 位小数；等级阈值 30/60/80 取闭区间下界。"""
    assert service.round1("33.45") == Decimal("33.5")
    assert service.round1("29.95") == Decimal("30.0")
    assert service.round1(100) == Decimal("100.0")
    assert [service.level_for(value) for value in ("29.9", 30, "59.9", 60, "79.9", 80)] == [
        "low", "medium", "medium", "high", "high", "critical"
    ]


@pytest.mark.unit
def test_pure_scorers_boundaries() -> None:
    """四维打分 0/100 端点：14 天外为 0、当天为 100、7 天逾期饱和。"""
    assert service.score_schedule(TODAY + timedelta(days=service.SCHEDULE_HORIZON), TODAY).score == Decimal("0.0")
    assert service.score_schedule(TODAY, TODAY).score == Decimal("100.0")
    assert service.score_overdue(TODAY, TODAY).score == Decimal("0.0")
    assert service.score_overdue(TODAY - timedelta(days=30), TODAY).score == Decimal("100.0")
    assert service.score_workload("张三", {"张三": service.WORKLOAD_THRESHOLD}).score == Decimal("0.0")
    assert service.score_workload("张三", {"张三": 99}).score == Decimal("100.0")
    assert service.score_dependency(None, {}).score is None
    assert service.score_dependency((), {}).score == Decimal("0.0")
    assert service.score_dependency(("1", "2"), {"1": "done", "2": "todo"}).score == Decimal("50.0")


@pytest.mark.unit
def test_primary_risk_tie_breaking_and_insufficient() -> None:
    """并列时按 docs/22 §22.4.3 顺序取首个（schedule 优先）；权重不足返回 insufficient。"""
    tied = service.combine([service.Factor("schedule", Decimal("60")), service.Factor("overdue", Decimal("70"))])
    assert tied[0] == Decimal("64.6") and tied[1] == "high" and tied[2] == "schedule"
    assert tied[3] == Decimal("0.65")
    heavier = service.combine([service.Factor("schedule", Decimal("20")), service.Factor("overdue", Decimal("70"))])
    assert heavier[2] == "overdue"
    thin = service.combine([service.Factor("workload", Decimal("100")), service.Factor("dependency", None, {}, ("dependencies",))])
    assert thin[:3] == (Decimal("0"), "insufficient", None) and thin[3] == Decimal("0.20")
    assert thin[4] == ["dependencies"]


@pytest.mark.contract
async def test_recompute_creates_snapshots_and_alerts(client, session, workspace) -> None:
    """critical 任务产出四类快照并按 `code:type:date` 去重键生成预警。"""
    ws = workspace["workspace"]
    due = (TODAY - timedelta(days=10)).isoformat()
    session.add_all([make_task(ws.id, f"BF-{index}", assignee="张三", due_date=due) for index in range(1, 6)])
    await session.commit()

    data = body(await client.post("/api/v1/risks/recompute", json={"project_id": str(workspace["projects"][0].id)}))
    assert data["computed"] == 5 * 3  # schedule/overdue/workload 三维有数据，依赖缺失被剔除
    assert data["alerts_created"] == 3 and data["alerts_reused"] == 0
    assert {item["level"] for item in data["snapshots"]} == {"Critical", "High"}
    schedule = next(item for item in data["snapshots"] if item["risk_type"] == "schedule")
    assert schedule["level"] == "Critical" and schedule["primary_risk_type"] == "schedule"
    assert schedule["factors"]["composite_score"] == 92.2
    assert schedule["factors"]["available_weight"] == 0.85
    assert schedule["data_quality"]["level"] == "medium" and "dependencies" in schedule["data_quality"]["missing"]
    assert schedule["trace"]["algorithm_version"] == "risk-score/v1"

    alerts = body(await client.get("/api/v1/alerts", params={"level": "Critical"}))
    keys = {item["dedup_key"] for item in alerts["items"]}
    assert f"BF:schedule:{TODAY.isoformat()}" in keys
    assert all(item["risk_type"] in service.RISK_TYPES for item in alerts["items"])


@pytest.mark.contract
async def test_recompute_is_idempotent_for_alerts(client, session, workspace) -> None:
    """同日重复重算复用已有预警，不重复插入。"""
    ws = workspace["workspace"]
    session.add_all([
        make_task(ws.id, f"OPS-{index}", project_code="OPS", assignee="李四", due_date=(TODAY - timedelta(days=9)).isoformat())
        for index in range(1, 5)
    ])
    await session.commit()
    first = body(await client.post("/api/v1/risks/recompute", json={}))
    second = body(await client.post("/api/v1/risks/recompute", json={}))
    assert first["alerts_created"] >= 1
    assert second["alerts_created"] == 0 and second["alerts_reused"] == first["alerts_created"]
    assert first["computed"] == second["computed"]


@pytest.mark.contract
async def test_list_and_get_risks_filters(client, session, workspace) -> None:
    """列表支持等级过滤与分页；详情跨租户一律 404。"""
    ws = workspace["workspace"]
    session.add(make_task(ws.id, "BF-1", assignee="张三", due_date=TODAY.isoformat()))
    await session.commit()
    await client.post("/api/v1/risks/recompute", json={})

    page = body(await client.get("/api/v1/risks", params={"level": "Critical", "page_size": 1}))
    assert page["page_size"] == 1 and len(page["items"]) == 1 and page["total"] >= 1
    assert page["items"][0]["level"] == "Critical"

    detail = body(await client.get(f"/api/v1/risks/{page['items'][0]['id']}"))
    assert detail["id"] == page["items"][0]["id"] and detail["score"] >= 80
    missing = await client.get(f"/api/v1/risks/{uuid.uuid4()}")
    assert missing.status_code == 404 and missing.json()["code"] == 10004

    other_ws = Workspace(name="其他空间", slug=f"other-{uuid.uuid4().hex[:6]}", owner_id=workspace["user"].id)
    session.add(other_ws)
    await session.flush()
    other = RiskSnapshot(workspace_id=other_ws.id, risk_type="schedule", score=Decimal("50.0"),
                         level="medium", algorithm_version="risk-score/v1", factors={}, sources=[],
                         computed_at=FIXED_NOW)
    session.add(other)
    await session.commit()
    foreign = await client.get(f"/api/v1/risks/{other.id}")
    assert foreign.status_code == 404


@pytest.mark.contract
async def test_patch_alert_state_machine(client, session, workspace) -> None:
    """resolved 写 resolved_at；dismissed 折算误报关闭；已关闭不可重开；非法状态 422。"""
    ws = workspace["workspace"]
    session.add_all([
        make_task(ws.id, f"BF-{index}", assignee="王五", due_date=(TODAY - timedelta(days=8)).isoformat())
        for index in range(1, 4)
    ])
    await session.commit()
    created = body(await client.post("/api/v1/risks/recompute", json={}))
    alerts = body(await client.get("/api/v1/alerts", params={"status": "open", "page_size": 100}))
    assert alerts["total"] >= created["alerts_created"] >= 1
    target, dismissed = alerts["items"][0], alerts["items"][1]

    resolved = body(await client.patch(f"/api/v1/alerts/{target['id']}", json={"status": "resolved", "note": "已修复"}))
    assert resolved["status"] == "resolved" and resolved["resolved_at"] is not None
    assert "已修复" in resolved["detail"]

    closed = body(await client.patch(f"/api/v1/alerts/{dismissed['id']}", json={"status": "dismissed"}))
    assert closed["status"] == "resolved" and closed["resolved_at"] is not None
    assert "resolution=false_positive" in closed["detail"]

    reopened = await client.patch(f"/api/v1/alerts/{target['id']}", json={"status": "open"})
    assert reopened.status_code == 409 and reopened.json()["code"] == 10010
    assert (await client.patch(f"/api/v1/alerts/{uuid.uuid4()}", json={"status": "open"})).status_code == 404
    bad = await client.patch(f"/api/v1/alerts/{dismissed['id']}", json={"status": "bogus"})
    assert bad.status_code == 422 and bad.json()["code"] == 10001

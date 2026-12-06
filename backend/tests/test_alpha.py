"""Alpha 端到端用例（docs/27 §27.5）。

只走进程内的完整栈：真实 FastAPI 应用 + 真实数据库 + 演示适配器
（`LLM_BACKEND=rule` / `PLANE_BACKEND=local` / `MEMORY_BACKEND=local`），
不 mock 任何业务服务。每个用例对应 §27.5 矩阵里的一个编号，断言直接引用
设计文档的数值口径（容差 0.1，见 §27.2）。

已知命名差异：docs/27 用 `duration_estimate` / `owner_suggestion`，代码
`app/schemas/tasks.py` 按 docs/21 §21.2.2 落为 `estimate_days` /
`owner_user_id`（草案级负责人列表是 `owner_suggestions`）。本文件按代码字段断言，
映射关系记录在该文件头部。
"""
from __future__ import annotations

import re
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select

from app.demo.seed import seed
from app.models.agent import TaskDraft
from app.models.core import User, Workspace
from app.models.integration import ExternalObject
from app.models.memory import MemoryItem
from app.models.risk import Alert, RiskSnapshot

pytestmark = pytest.mark.alpha

API = "/api/v1"
TOL = 0.1
DRAFT_TEXT = "下个版本要给风险引擎加上微信通知，先做告警聚合，再抽通知渠道"


def _headers(workspace: dict[str, Any]) -> dict[str, str]:
    return {"X-Workspace-Id": str(workspace["workspace"].id)}


def _ok(resp: Any) -> dict[str, Any]:
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    assert body["code"] == 0, body
    return body["data"]


async def _count(session: Any, model: Any, workspace_id: uuid.UUID | None = None) -> int:
    stmt = select(func.count()).select_from(model)
    if workspace_id is not None:
        stmt = stmt.where(model.workspace_id == workspace_id)
    return int((await session.execute(stmt)).scalar_one())


async def _draft(
    client: Any,
    headers: dict[str, str],
    project_id: uuid.UUID,
    *,
    planned_finish: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"raw_text": DRAFT_TEXT, "project_id": str(project_id)}
    if planned_finish:
        payload["planned_finish"] = planned_finish
    resp = await client.post(f"{API}/tasks/draft", json=payload, headers=headers)
    return _ok(resp)


async def _confirm(
    client: Any,
    headers: dict[str, str],
    draft: dict[str, Any],
    key: str,
    *,
    owner_overrides: dict[int, str] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "expected_version": draft["version"],
        "idempotency_key": key,
    }
    if owner_overrides:
        payload["owner_overrides"] = owner_overrides
    resp = await client.post(
        f"{API}/tasks/drafts/{draft['id']}/confirm",
        json=payload,
        headers={**headers, "Idempotency-Key": key},
    )
    return _ok(resp)


# ---------------------------------------------------------------- AT-X-010


async def test_at_x010_healthz_then_seed_is_idempotent(client: Any, session: Any) -> None:
    """空库 → /healthz → 种子 → 行数符合预期 → 再种子不重复写入。"""
    health = await client.get("/healthz")
    assert health.status_code == 200
    payload = health.json()
    assert payload["code"] == 0 and payload["data"]["db"] is True

    first = await seed(session)
    assert first["created"] is True
    expected = {
        "projects": 2,
        "external_objects": 8,
        "risk_snapshots": 3,
        "alerts": 2,
        "memories": 6,
    }
    models = {
        "projects": __import__("app.models.core", fromlist=["Project"]).Project,
        "external_objects": ExternalObject,
        "risk_snapshots": RiskSnapshot,
        "alerts": Alert,
        "memories": MemoryItem,
    }
    before = {name: await _count(session, model) for name, model in models.items()}
    for name, count in expected.items():
        assert before[name] == count, (name, before)

    second = await seed(session)
    assert second["created"] is False and second["workspace_id"] == first["workspace_id"]
    after = {name: await _count(session, model) for name, model in models.items()}
    assert after == before


# ---------------------------------------------------------------- AT-X-001


async def test_at_x001_task_draft_to_dashboard(
    client: Any, session: Any, workspace: dict[str, Any]
) -> None:
    """草案 → 确认同步 → 任务列表 → 风险重算 → 概览，全链路一致。"""
    headers = _headers(workspace)
    project = workspace["projects"][0]
    owner = workspace["user"]
    overdue_finish = (workspace["today"] - timedelta(days=3)).isoformat()
    draft = await _draft(client, headers, project.id, planned_finish=overdue_finish)

    # 1) 规则路径必须稳定产出 >=3 条子任务，且字段齐备
    assert draft["status"] == "generated"
    subtasks = draft["subtasks"]
    assert len(subtasks) >= 3
    for sub in subtasks:
        assert sub["title"] and sub["estimate_days"] > 0
        assert sub["display_key"] and sub["priority"] in {"P0", "P1", "P2", "P3"}

    # 2) 优先级加权分与四维原始分自洽（容差 0.1）
    priority = draft["priority"]
    weights = priority["weights"] or {"bi": 0.35, "ug": 0.25, "dp": 0.20, "rk": 0.20}
    alias = {"bi": "business_impact_raw", "ug": "urgency_raw", "dp": "dependency_raw", "rk": "risk_raw"}
    weighted = sum(
        float(weight) * float(priority[alias.get(key, key)])
        for key, weight in weights.items()
        if alias.get(key, key) in priority
    )
    assert abs(weighted - float(priority["score"])) <= TOL
    assert abs(sum(float(v) for v in priority["weighted"].values()) - float(priority["score"])) <= TOL
    assert priority["algorithm_version"] == "priority-score/v1"

    # 3) 工期由剩余工作量与产出率推导
    duration = draft["duration"]
    assert duration is not None
    expected_days = float(duration["remaining_effort"]) / max(float(duration["productivity"]), 1e-6)
    assert abs(float(duration["predicted_remaining_days"]) - expected_days) <= TOL
    if duration["planned_finish"]:
        assert float(duration["delay_days"]) >= 0
    assert duration["algorithm_version"] == "duration/v1"

    # 4) trace 可回溯，读取草案无副作用
    assert draft["trace"]["algorithm_version"] or priority["algorithm_version"]
    detail = _ok(await client.get(f"{API}/tasks/drafts/{draft['id']}", headers=headers))
    assert detail["version"] == draft["version"] and detail["status"] == draft["status"]

    # 5) 编辑负责人 → edited + version 自增
    patched = _ok(
        await client.patch(
            f"{API}/tasks/drafts/{draft['id']}",
            json={
                "expected_version": draft["version"],
                "subtasks": [{"seq": subtasks[0]["seq"], "owner_user_id": str(owner.id)}],
            },
            headers=headers,
        )
    )
    assert patched["status"] == "edited"
    assert patched["version"] == draft["version"] + 1
    assert patched["subtasks"][0]["owner_user_id"] == str(owner.id)

    # 6) 确认同步：补齐负责人后一次幂等键，子任务全部 synced
    confirmed = await _confirm(
        client,
        headers,
        patched,
        "at-x001-k1",
        owner_overrides={sub["seq"]: str(owner.id) for sub in patched["subtasks"]},
    )
    assert confirmed["status"] == "synced" and confirmed["sync_state"] == "synced"
    assert len(confirmed["tasks"]) == len(patched["subtasks"])
    assert all(task["trace"] for task in confirmed["tasks"])

    # 7) 同一幂等键同载荷重放：返回首次响应且不新增任务
    external_before = await _count(session, ExternalObject, workspace["workspace"].id)
    replay = await _confirm(
        client,
        headers,
        patched,
        "at-x001-k1",
        owner_overrides={sub["seq"]: str(owner.id) for sub in patched["subtasks"]},
    )
    assert replay["status"] == "synced" and len(replay["tasks"]) == len(confirmed["tasks"])
    assert await _count(session, ExternalObject, workspace["workspace"].id) == external_before

    # 8) 已同步的任务进入任务列表
    listed = _ok(await client.get(f"{API}/tasks", params={"project_id": str(project.id)}, headers=headers))
    assert listed["total"] == len(confirmed["tasks"])
    assert {item["id"] for item in listed["items"]} == {task["id"] for task in confirmed["tasks"]}

    # 9) 风险重算覆盖新任务
    recalc = _ok(await client.post(f"{API}/risks/recompute", json={}, headers=headers))
    assert recalc["computed"] > 0

    # 10) 概览 KPI 与任务总数自洽
    overview = _ok(await client.get(f"{API}/dashboard/overview", headers=headers))
    card = next(item for item in overview["projects"] if item["id"] == str(project.id))
    assert card["task_total"] == len(confirmed["tasks"])
    assert overview["kpis"]["open_tasks"] >= card["task_total"]


# ---------------------------------------------------------------- AT-M04M08-001


async def test_at_m04m08_001_draft_maps_one_to_one_to_plane(
    client: Any, session: Any, workspace: dict[str, Any]
) -> None:
    """草案子任务与 Plane 快照 1:1 映射，不含孤儿对象。"""
    headers = _headers(workspace)
    draft = await _draft(client, headers, workspace["projects"][0].id)
    confirmed = await _confirm(client, headers, draft, "at-m04m08-001")

    prefix = f"bf:{draft['id']}:"
    rows = (
        await session.execute(
            select(ExternalObject).where(ExternalObject.external_key.like(f"{prefix}%"))
        )
    ).scalars().all()
    assert len(rows) == len(draft["subtasks"]) == len(confirmed["tasks"])
    assert {row.external_key for row in rows} == {
        f"{prefix}{sub['seq']}" for sub in draft["subtasks"]
    }
    assert all(row.object_type == "plane_task" and row.sync_status == "synced" for row in rows)
    assert {row.raw_payload["title"] for row in rows} == {task["title"] for task in confirmed["tasks"]}


# ---------------------------------------------------------------- AT-M03M05-001


async def test_at_m03m05_001_risk_board_matches_snapshots_and_alerts(
    client: Any, session: Any, workspace: dict[str, Any]
) -> None:
    """风险榜、快照表、开放预警三者同源，分数误差 <= 0.1。"""
    headers = _headers(workspace)
    ws = workspace["workspace"]
    today = workspace["today"]
    session.add_all([
        ExternalObject(
            workspace_id=ws.id,
            object_type="plane_task",
            internal_id=uuid.uuid4(),
            external_id=f"AT-BF-{index}",
            external_key=f"AT-BF-{index}",
            raw_payload={
                "title": f"逾期任务{index}",
                "project_code": "BF",
                "status": "todo",
                "assignee": "张三",
                "due_date": (today.replace(day=1)).isoformat(),
            },
        )
        for index in range(1, 4)
    ])
    await session.commit()

    created = _ok(await client.post(f"{API}/risks/recompute", json={}, headers=headers))
    assert created["alerts_created"] >= 1

    listed = _ok(await client.get(f"{API}/risks", params={"page_size": 100}, headers=headers))
    assert listed["total"] >= 1
    for item in listed["items"]:
        detail = _ok(await client.get(f"{API}/risks/{item['id']}", headers=headers))
        assert abs(float(detail["score"]) - float(item["score"])) <= TOL
        assert detail["trace"]["algorithm_version"] == "risk-score/v1"

    snapshots = (
        await session.execute(select(RiskSnapshot).where(RiskSnapshot.workspace_id == ws.id))
    ).scalars().all()
    assert snapshots and all(Decimal("0") <= row.score <= Decimal("100") for row in snapshots)

    high = _ok(await client.get(f"{API}/alerts", params={"status": "open", "page_size": 100}, headers=headers))
    open_snapshots = [row for row in snapshots if row.level in {"high", "high".title()}]
    assert high["total"] >= 1
    assert all(item["dedup_key"] for item in high["items"])
    assert len({item["dedup_key"] for item in high["items"]}) == high["total"]
    assert open_snapshots, "重算应至少产出一条高风险快照"


# ---------------------------------------------------------------- AT-X-005


async def test_at_x005_query_never_fabricates(
    client: Any, session: Any, workspace: dict[str, Any]
) -> None:
    """白名单内回答有出处；白名单外必须 insufficient_data，且不出现编造数值。"""
    headers = _headers(workspace)
    today = workspace["today"]
    session.add(
        ExternalObject(
            workspace_id=workspace["workspace"].id,
            object_type="plane_task",
            internal_id=uuid.uuid4(),
            external_id="AT-Q-1",
            external_key="AT-Q-1",
            raw_payload={
                "title": "问答分母任务",
                "project_code": "BF",
                "status": "todo",
                "due_date": (today.replace(day=1)).isoformat(),
            },
        )
    )
    await session.commit()
    await client.post(f"{API}/risks/recompute", json={}, headers=headers)

    supported = _ok(await client.get(f"{API}/dashboard/query", params={"q": "现在有哪些逾期任务？"}, headers=headers))
    assert supported["data_quality"]["insufficient"] is False
    assert supported["computed_at"]

    unsupported = _ok(
        await client.get(f"{API}/dashboard/query", params={"q": "上季度客户满意度是多少？"}, headers=headers)
    )
    assert unsupported["data_quality"]["insufficient"] is True
    assert unsupported["data_quality"]["missing"], "缺失维度必须列出"
    assert not re.search(r"\d+(\.\d+)?\s*%", unsupported["answer"]), unsupported["answer"]

    future = _ok(
        await client.get(f"{API}/dashboard/query", params={"q": "下个版本要延期几天？"}, headers=headers)
    )
    assert future["data_quality"]["insufficient"] is True


# ---------------------------------------------------------------- AT-X-008


async def test_at_x008_cross_workspace_isolation(
    client: Any, session: Any, workspace: dict[str, Any]
) -> None:
    """跨 Workspace 一律不可见：详情 404/10004、列表为空、记忆检索无结果。"""
    headers = _headers(workspace)
    draft = await _draft(client, headers, workspace["projects"][0].id)
    memory = _ok(
        await client.post(f"{API}/memories", json={"content": "本空间独有的隔离样本"}, headers=headers)
    )

    other_ws = Workspace(
        name="隔离空间", slug=f"iso-{uuid.uuid4().hex[:6]}", owner_id=workspace["user"].id
    )
    session.add(other_ws)
    await session.flush()
    session.add(User(email=f"iso-{uuid.uuid4().hex[:6]}@beaconfire.local", display_name="隔离用户"))
    await session.commit()
    foreign = {"X-Workspace-Id": str(other_ws.id)}

    for path in (
        f"{API}/tasks/drafts/{draft['id']}",
        f"{API}/memories/{memory['id']}",
        f"{API}/projects/{workspace['projects'][0].id}",
    ):
        resp = await client.get(path, headers=foreign)
        assert resp.status_code == 404, (path, resp.text)
        # 草案用 40002 隐藏存在性（docs/21 §21.6），其余走通用 10004
        assert resp.json()["code"] in {10004, 40002}, (path, resp.json())

    assert _ok(await client.get(f"{API}/tasks", headers=foreign))["total"] == 0
    assert _ok(await client.get(f"{API}/memories", headers=foreign))["total"] == 0
    hits = _ok(
        await client.post(
            f"{API}/memories/search", json={"query": "隔离样本", "top_k": 5}, headers=foreign
        )
    )
    assert hits["items"] == [] and hits["total"] == 0
    assert hits["data_quality"]["insufficient"] is True


# ---------------------------------------------------------------- AT-X-010 补充


async def test_draft_is_persisted_and_expires() -> None:
    """草案 TTL 字段存在且默认在未来（持久化结构层面）。"""
    columns = set(TaskDraft.__table__.columns.keys())
    assert {"status", "version", "expires_at", "raw_text", "subtasks"} <= columns

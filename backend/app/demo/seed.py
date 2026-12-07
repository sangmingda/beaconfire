"""演示种子数据（docs/27 §27.3、docs/18 §18.6）。

全部为虚构数据，`APP_MODE=demo` 时由 `python -m app.demo.seed` 写入；
幂等：Workspace 已存在则直接返回既有 ID，不重复插入。
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.clock import get_clock
from ..models.collab import ActionItem, Decision, Meeting
from ..models.core import Project, User, Workspace, WorkspaceMember
from ..models.integration import Connector, ExternalObject
from ..models.memory import MemoryItem, MemorySource
from ..models.risk import Alert, RiskSnapshot

WORKSPACE_SLUG = "beaconfire"

MEMBERS = [
    ("liming@beaconfire.local", "李明", "owner"),
    ("wangfang@beaconfire.local", "王芳", "admin"),
    ("chenyu@beaconfire.local", "陈宇", "member"),
    ("zhaomin@beaconfire.local", "赵敏", "member"),
]

# (external_key, external_id, title, assignee, due_offset_days, estimate_days, status, project_code)
TASKS = [
    ("bf:task:101", "plane-task-101", "告警聚合规则设计", "李明", 2, 2.0, "in_progress", "BF"),
    ("bf:task:102", "plane-task-102", "通知渠道抽象层", "王芳", 4, 1.5, "todo", "BF"),
    ("bf:task:103", "plane-task-103", "企业微信机器人接入", "王芳", 6, 1.0, "todo", "BF"),
    ("bf:task:104", "plane-task-104", "预警推送策略与静默时段", "陈宇", 9, 1.0, "todo", "BF"),
    ("ops:task:201", "plane-task-201", "巡检脚本迁移", "陈宇", -2, 3.0, "in_progress", "OPS"),
    ("ops:task:202", "plane-task-202", "日志采集器升级", "赵敏", 3, 2.0, "todo", "OPS"),
]

MEMORIES = [
    ("decision", "平台风险评分统一采用 risk-score/v1，权重变更需走评审流程。", 0.9),
    ("project", "烽火台平台 v1.5 演示环境只做本地部署，不接入真实 Plane 实例。", 0.8),
    ("technical", "前端固定 Next.js 14.2 + React 18.3，避免构建期依赖波动。", 0.75),
    ("experience", "上次迭代因为缺少静默时段设计，凌晨误报了 37 条预警。", 0.85),
    ("task", "王芳负责通知渠道抽象层与企业微信接入，两条任务存在先后依赖。", 0.6),
    ("project", "运维自动化项目本周五交付，巡检脚本迁移已逾期两天。", 0.88),
]


async def _get_or_create_workspace(session: AsyncSession) -> tuple[Workspace, dict[str, User], bool]:
    existing = (
        await session.execute(select(Workspace).where(Workspace.slug == WORKSPACE_SLUG))
    ).scalar_one_or_none()
    users: dict[str, User] = {}
    if existing is not None:
        for u in (await session.execute(select(User))).scalars().all():
            users[u.display_name] = u
        return existing, users, False

    for email, name, role in MEMBERS:
        user = User(email=email, display_name=name)
        session.add(user)
        await session.flush()
        users[name] = user
        _ = role

    owner = users["李明"]
    ws = Workspace(
        name="烽火台演示空间",
        slug=WORKSPACE_SLUG,
        owner_id=owner.id,
        description="演示用 Workspace：任务拆解、风险预警、会议协同、统一问答四条主线。",
        settings={"timezone": "Asia/Shanghai", "demo": True},
    )
    session.add(ws)
    await session.flush()
    for _email, name, role in MEMBERS:
        session.add(
            WorkspaceMember(
                workspace_id=ws.id,
                user_id=users[name].id,
                role=role,
                is_default=name == "李明",
            )
        )
    await session.flush()
    return ws, users, True


async def seed(session: AsyncSession) -> dict[str, Any]:
    ws, users, created = await _get_or_create_workspace(session)
    if not created:
        await session.commit()
        result = {
            "workspace_id": str(ws.id),
            "slug": ws.slug,
            "created": False,
            "projects": {
                p.code: str(p.id)
                for p in (await session.execute(select(Project).where(Project.workspace_id == ws.id)))
                .scalars()
                .all()
            },
        }
        return result

    today: date = get_clock().now().date()
    projects: dict[str, Project] = {}
    for code, name, due_offset, progress in (
        ("BF", "烽火台平台", 20, Decimal("45.00")),
        ("OPS", "运维自动化", 5, Decimal("70.00")),
    ):
        project = Project(
            workspace_id=ws.id,
            code=code,
            name=name,
            status="active",
            owner_id=users["李明"].id,
            start_date=today - timedelta(days=30),
            due_date=today + timedelta(days=due_offset),
            progress=progress,
        )
        session.add(project)
        projects[code] = project
    await session.flush()

    connector = Connector(
        workspace_id=ws.id,
        provider="plane",
        base_url="local://plane",
        status="active",
        config={"mode": "local", "note": "demo 模式不访问真实 Plane"},
    )
    session.add(connector)
    await session.flush()

    for code, project in projects.items():
        session.add(
            ExternalObject(
                workspace_id=ws.id,
                connector_id=connector.id,
                object_type="plane_project",
                internal_id=project.id,
                external_id=f"plane-project-{code.lower()}",
                external_key=f"bf:project:{code}",
                sync_status="synced",
                last_synced_at=get_clock().now(),
                raw_payload={"name": project.name, "identifier": code, "status": "active"},
            )
        )

    now = get_clock().now()
    for key, ext_id, title, assignee, due_off, estimate, status, code in TASKS:
        session.add(
            ExternalObject(
                workspace_id=ws.id,
                connector_id=connector.id,
                object_type="plane_task",
                internal_id=uuid.uuid4(),
                external_id=ext_id,
                external_key=key,
                sync_status="synced",
                last_synced_at=now,
                raw_payload={
                    "title": title,
                    "project_code": code,
                    "project_external_id": f"plane-project-{code.lower()}",
                    "status": status,
                    "assignee": assignee,
                    "due_date": (today + timedelta(days=due_off)).isoformat(),
                    "estimate_days": estimate,
                },
            )
        )

    meeting = Meeting(
        workspace_id=ws.id,
        project_id=projects["BF"].id,
        title="烽火台平台第 6 次迭代评审",
        status="structured",
        held_at=now - timedelta(days=1, hours=2),
        transcript="李明：告警聚合规则设计本周必须收口。王芳：通知渠道抽象层依赖企业微信接口，预计周五完成。陈宇：预警推送要加静默时段。",
        summary="评审确认告警聚合与通知渠道两条主线，补充静默时段需求。",
        participants=["李明", "王芳", "陈宇"],
    )
    session.add(meeting)
    await session.flush()

    action_items = [
        ("完成告警聚合规则设计评审", "李明", 2, "open"),
        ("补齐通知渠道抽象层单测", "王芳", 4, "open"),
        ("预警推送增加静默时段配置", "陈宇", 6, "open"),
    ]
    for title, owner, due_off, status in action_items:
        session.add(
            ActionItem(
                workspace_id=ws.id,
                meeting_id=meeting.id,
                project_id=projects["BF"].id,
                title=title,
                owner_id=users[owner].id,
                due_date=today + timedelta(days=due_off),
                status=status,
            )
        )

    for statement, status in (
        ("风险评分统一使用 risk-score/v1，权重变更必须评审。", "confirmed"),
        ("v1.5 演示环境不接真实 Plane，仅用本地适配器。", "confirmed"),
    ):
        session.add(
            Decision(
                workspace_id=ws.id,
                meeting_id=meeting.id,
                project_id=projects["BF"].id,
                statement=statement,
                status=status,
                decided_at=now - timedelta(days=1),
            )
        )

    for memory_type, content, importance in MEMORIES:
        item = MemoryItem(
            workspace_id=ws.id,
            project_id=projects["BF"].id,
            memory_type=memory_type,
            content=content,
            # 与 M07 服务层同一算法：sha256(normalized_text)（docs/24 §24.4.2）。
            content_hash=hashlib.sha256(" ".join(content.split()).encode("utf-8")).hexdigest(),
            importance=Decimal(str(importance)),
            confidence=Decimal("0.80"),
            status="active",
            review_status="approved",
            metadata_={"source": "seed"},
        )
        session.add(item)
        await session.flush()
        # 每条记忆都必须可追溯（docs/07），种子数据也不例外地挂一条来源。
        session.add(
            MemorySource(
                workspace_id=ws.id,
                memory_item_id=item.id,
                source_type="platform_project",
                source_id=projects["BF"].id,
                label="烽火台平台 · 种子数据",
            )
        )
    await session.flush()

    for code, score, level, risk_type, factors in (
        ("OPS", 82.5, "critical", "overdue", {"delay_days": 2, "estimate_days": 3.0, "assignee_load": 0.8}),
        ("BF", 61.0, "high", "schedule", {"delay_days": 0, "due_in_days": 2, "progress_gap": 0.25}),
        ("BF", 33.5, "medium", "dependency", {"blocked_tasks": 1}),
    ):
        snap = RiskSnapshot(
            workspace_id=ws.id,
            project_id=projects[code].id,
            task_external_id="plane-task-201" if code == "OPS" else None,
            risk_type=risk_type,
            score=Decimal(str(score)),
            level=level,
            algorithm_version="risk-score/v1",
            factors=factors,
            sources=[{"type": "plane_task", "id": "plane-task-201", "label": "巡检脚本迁移"}]
            if code == "OPS"
            else [{"type": "platform_project", "id": code, "label": code}],
            computed_at=now - timedelta(hours=1),
        )
        session.add(snap)
        await session.flush()
        if level in ("critical", "high"):
            session.add(
                Alert(
                    workspace_id=ws.id,
                    project_id=projects[code].id,
                    risk_snapshot_id=snap.id,
                    dedup_key=f"{code}:{risk_type}:{now.date().isoformat()}",
                    level=level,
                    title=f"{projects[code].name} 出现{risk_type}风险",
                    detail=f"评分 {score}，等级 {level}。",
                    status="open",
                )
            )

    await session.commit()
    return {
        "workspace_id": str(ws.id),
        "slug": ws.slug,
        "created": True,
        "projects": {code: str(p.id) for code, p in projects.items()},
        "tasks": len(TASKS),
        "memories": len(MEMORIES),
        "alerts": 2,
        "connectors": 1,
        "webhook_events": 0,
    }

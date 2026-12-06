"""demo 模式的 Plane 连接器：用 `integration.external_objects` 的快照冒充 Plane。

为什么需要它：演示环境没有可用 Plane，但任务拆解、任务列表、风险计算、仪表盘投影
全都需要「Plane 里的任务」这一事实源。本实现把 `raw_payload` 当作 Plane 的本地镜像：
- `plane_project` 行 → 项目快照（name / identifier / status）
- `plane_task` 行    → 任务快照（title / status / assignee / due_date / estimate_days）

契约与 live 实现完全一致（`app.adapters.protocols.PlaneConnector`），切换只改
`PLANE_BACKEND=live` 并注入真实实现，业务层无感知（docs/18 §18.12）。
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.integration import ExternalObject
from ..repositories.integration import ConnectorRepository, ExternalObjectRepository
from .protocols import PlaneProject, PlaneTask, TaskWriteDTO


def _to_project(row: ExternalObject) -> PlaneProject:
    raw = row.raw_payload or {}
    return PlaneProject(
        external_id=row.external_id,
        name=str(raw.get("name") or row.external_key or row.external_id),
        identifier=str(raw.get("identifier") or row.external_id),
        status=raw.get("status"),
        raw=dict(raw),
    )


def _to_task(row: ExternalObject) -> PlaneTask:
    raw = row.raw_payload or {}
    return PlaneTask(
        external_id=row.external_id,
        title=str(raw.get("title") or row.external_key or row.external_id),
        project_external_id=str(raw.get("project_external_id") or ""),
        external_key=row.external_key,
        status=str(raw.get("status") or "todo"),
        assignee=raw.get("assignee"),
        due_date=raw.get("due_date"),
        estimate_days=raw.get("estimate_days"),
        raw=dict(raw),
    )


class LocalPlaneAdapter:
    """基于本地快照的 `PlaneConnector` 实现（`PLANE_BACKEND=local`）。"""

    name = "local"
    model = "local-snapshot/v1"

    def __init__(self, session: AsyncSession, workspace_id: uuid.UUID) -> None:
        self.session = session
        self.workspace_id = workspace_id
        self.objects = ExternalObjectRepository(session, workspace_id)
        self.connectors = ConnectorRepository(session, workspace_id)

    async def _connector_id(self) -> uuid.UUID:
        connector = await self.connectors.by_provider("plane")
        if connector is None:
            connector = await self.connectors.insert(
                # provider 与 base_url 由仓储补齐 workspace_id，禁止客户端指定。
                type(self.connectors.model)(
                    provider="plane",
                    base_url="local://plane",
                    status="active",
                    config={"mode": "local"},
                )
            )
        return connector.id

    # ---- 读 ----
    async def list_projects(self, *, workspace_id: uuid.UUID) -> list[PlaneProject]:
        rows = await self.objects.list_by_type("plane_project")
        return [_to_project(r) for r in rows]

    async def list_tasks(
        self, *, workspace_id: uuid.UUID, project_external_id: str
    ) -> list[PlaneTask]:
        rows = await self.objects.list_by_type("plane_task")
        tasks = [_to_task(r) for r in rows]
        if not project_external_id:
            return tasks
        return [t for t in tasks if t.project_external_id == project_external_id]

    async def get_task(self, *, workspace_id: uuid.UUID, external_id: str) -> PlaneTask | None:
        row = await self.objects.by_external_id("plane_task", external_id)
        return _to_task(row) if row is not None else None

    async def find_by_key(self, *, workspace_id: uuid.UUID, external_key: str) -> PlaneTask | None:
        """`external_key` 幂等的查询入口（`bf:<draft_id>:<sub_index>`）。"""
        row = await self.objects.by_external_key(external_key)
        return _to_task(row) if row is not None else None

    # ---- 写 ----
    async def create_tasks(
        self, *, workspace_id: uuid.UUID, tasks: list[TaskWriteDTO]
    ) -> list[PlaneTask]:
        connector_id = await self._connector_id()
        created: list[PlaneTask] = []
        for dto in tasks:
            existing = await self.objects.by_external_key(dto.external_key)
            if existing is not None:
                # 幂等：同一 external_key 只建一次，重复调用返回既有快照。
                created.append(_to_task(existing))
                continue
            payload: dict[str, Any] = {
                "title": dto.title,
                "project_external_id": dto.project_external_id,
                "status": "todo",
                "assignee": dto.assignee,
                "due_date": dto.due_date,
                "estimate_days": dto.estimate_days,
                "description": dto.description,
            }
            row = await self.objects.insert(
                ExternalObject(
                    connector_id=connector_id,
                    object_type="plane_task",
                    external_id=f"plane-task-{uuid.uuid4().hex[:10]}",
                    external_key=dto.external_key,
                    internal_id=uuid.uuid4(),
                    raw_payload=payload,
                    sync_status="synced",
                    last_synced_at=None,
                )
            )
            created.append(_to_task(row))
        return created

    async def update_task(
        self, *, workspace_id: uuid.UUID, external_id: str, patch: dict[str, Any]
    ) -> PlaneTask:
        from ..core.errors import not_found

        row = await self.objects.by_external_id("plane_task", external_id)
        if row is None:
            raise not_found(f"Plane 任务 {external_id} 不存在")
        merged = dict(row.raw_payload or {})
        merged.update(patch)
        row.raw_payload = merged
        await self.objects.save(row)
        return _to_task(row)

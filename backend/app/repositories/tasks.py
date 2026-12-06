"""任务域仓储：Plane 任务映射与确认幂等（docs/21 §21.2.3、§21.9）。

两处与 docs/21 的差异都在这里收口，服务层按接口用，不感知：

1. `PlaneConnector` 协议只有 `create_tasks / list_tasks / get_task / update_task`，没有按键查询，
   所以「同一份草案重复确认不重复建任务」只能靠 `external_key` 幂等（`bf:<draft_id>:<seq>`）
   加上本仓的映射读写。
2. `integration.idempotency_keys` 不在 `docs/09` §9.3 的 18 张表清单里，`agent.task_drafts`
   又是「一草案一确认」的一对一关系，故幂等记录落在草案行的 `confirm_key /
   confirm_request_hash / confirm_response` 三列，语义与 §21.9 一致。
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.agent import TaskDraft as TaskDraftRow
from ..models.core import Project
from ..models.integration import ExternalObject
from .integration import ConnectorRepository, ExternalObjectRepository

PLANE_TASK = "plane_task"
PLANE_PROJECT = "plane_project"


class PlaneTaskRepository:
    """Plane 对象在平台侧的投影：只读写 `integration.external_objects`，不发起远端调用。"""

    def __init__(self, session: AsyncSession, workspace_id: uuid.UUID) -> None:
        self.session = session
        self.workspace_id = workspace_id
        self._objects = ExternalObjectRepository(session, workspace_id)
        self._connectors = ConnectorRepository(session, workspace_id)

    async def connector_id(self) -> uuid.UUID | None:
        connector = await self._connectors.by_provider("plane")
        return None if connector is None else connector.id

    async def project_external_id(self, project: Project | None) -> str | None:
        """本地项目 → Plane 项目外部 id。

        优先用 `internal_id` 精确命中；种子数据只写了 `external_key='bf:project:<code>'` 与
        `raw_payload.identifier`，所以再按 code 兜底，最后才回落到约定命名。
        """
        if project is None:
            return None
        rows = await self._objects.list_by_type(PLANE_PROJECT)
        for row in rows:
            if row.internal_id is not None and row.internal_id == project.id:
                return row.external_id
        for row in rows:
            payload = row.raw_payload or {}
            if payload.get("identifier") == project.code or payload.get("code") == project.code:
                return row.external_id
            if row.external_key in {f"bf:project:{project.code}", project.code}:
                return row.external_id
        return f"plane-project-{project.code.lower()}"

    async def tasks_by_external_id(self) -> dict[str, ExternalObject]:
        rows = await self._objects.list_by_type(PLANE_TASK)
        return {row.external_id: row for row in rows if row.external_id}

    async def by_external_id(self, external_id: str) -> ExternalObject | None:
        return await self._objects.by_external_id(PLANE_TASK, external_id)

    async def put_task(
        self,
        *,
        external_id: str,
        external_key: str,
        draft_id: uuid.UUID,
        raw_payload: dict[str, Any],
    ) -> ExternalObject:
        return await self._objects.put(
            connector_id=await self.connector_id(),
            object_type=PLANE_TASK,
            external_id=external_id,
            external_key=external_key,
            internal_id=draft_id,
            raw_payload=raw_payload,
            sync_status="synced",
        )


class IdempotencyRepository:
    """草案确认的幂等记录（`scope=confirm:{draft_id}` 落在草案行上）。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def fingerprint(payload: Any) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def record_of(draft: TaskDraftRow) -> tuple[str | None, str | None, Any]:
        return draft.confirm_key, draft.confirm_request_hash, draft.confirm_response

    async def record(
        self,
        draft: TaskDraftRow,
        *,
        key: str,
        request_hash: str,
        response: Any = None,
    ) -> None:
        draft.confirm_key = key
        draft.confirm_request_hash = request_hash
        draft.confirm_response = response
        self.session.add(draft)
        await self.session.flush()

    async def clear(self, draft: TaskDraftRow) -> None:
        draft.confirm_key = None
        draft.confirm_request_hash = None
        draft.confirm_response = None
        self.session.add(draft)
        await self.session.flush()


__all__ = ["IdempotencyRepository", "PLANE_PROJECT", "PLANE_TASK", "PlaneTaskRepository"]

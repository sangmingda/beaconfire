"""Agent 域仓储：任务草案与 Agent 运行记录（docs/21 §21.2.3、§21.6）。

`agent_runs` 只追加：每次草案生成写一条 `purpose='task_breakdown'`，草案行用 `run_id` 引用，
用来回答「这段拆条是模型给的还是规则给的」。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from ..core.errors import draft_or_task_not_found
from ..models.agent import AgentRun, AgentToolCall, TaskDraft as TaskDraftRow
from .base import BaseRepository


class AgentRunRepository(BaseRepository[AgentRun]):
    model = AgentRun

    async def start(
        self,
        *,
        agent_name: str,
        purpose: str,
        model: str,
        payload: dict[str, Any],
    ) -> AgentRun:
        run = AgentRun(
            id=uuid.uuid4(),
            agent_name=agent_name,
            purpose=purpose,
            model=model,
            status="running",
            input=payload,
        )
        return await self.insert(run)

    async def page_runs(
        self,
        *,
        purpose: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[AgentRun], int]:
        """运行记录分页：统一按 `created_at` 倒序，过滤条件为空即不过滤。"""
        stmt = self._scoped().order_by(AgentRun.created_at.desc())
        if purpose:
            stmt = stmt.where(AgentRun.purpose == purpose)
        if status:
            stmt = stmt.where(AgentRun.status == status)
        return await self.page(stmt, page=page, page_size=page_size)

    async def finish(
        self,
        run: AgentRun,
        *,
        status: str,
        output: dict[str, Any] | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        latency_ms: int | None = None,
        degraded: bool = False,
        finished_at: datetime,
    ) -> AgentRun:
        run.status = status
        run.output = output
        run.tokens_in = tokens_in
        run.tokens_out = tokens_out
        run.latency_ms = latency_ms
        run.degraded = degraded
        run.finished_at = finished_at
        return await self.save(run)


class AgentToolCallRepository(BaseRepository[AgentToolCall]):
    """工具调用轨迹：只读查询 + 追加写入（`agent_tool_calls` 只追加）。"""

    model = AgentToolCall

    async def list_by_run(self, run_id: uuid.UUID) -> list[AgentToolCall]:
        stmt = (
            self._scoped()
            .where(AgentToolCall.run_id == run_id)
            .order_by(AgentToolCall.created_at, AgentToolCall.tool_name)
        )
        return await self.list_all(stmt)

    async def add(
        self,
        *,
        run_id: uuid.UUID,
        tool_name: str,
        arguments: dict[str, Any],
        status: str = "ok",
        result: dict[str, Any] | None = None,
        latency_ms: int | None = None,
    ) -> AgentToolCall:
        call = AgentToolCall(
            id=uuid.uuid4(),
            workspace_id=self.workspace_id,
            run_id=run_id,
            tool_name=tool_name,
            arguments=arguments,
            status=status,
            result=result,
            latency_ms=latency_ms,
        )
        return await self.insert(call)


class TaskDraftRepository(BaseRepository[TaskDraftRow]):
    model = TaskDraftRow

    async def insert_draft(self, draft: TaskDraftRow) -> TaskDraftRow:
        return await self.insert(draft)

    async def require_draft(self, draft_id: uuid.UUID) -> TaskDraftRow:
        draft = await self.get(draft_id)
        if draft is None:
            # 不存在与跨 Workspace 同码同文案：`_scoped()` 已带 workspace_id。
            raise draft_or_task_not_found()
        return draft

    async def locked(self, draft_id: uuid.UUID) -> TaskDraftRow:
        """确认链路里的行锁（docs/21 §21.9）；SQLite 方言忽略 FOR UPDATE。"""
        stmt = self._scoped().where(TaskDraftRow.id == draft_id).with_for_update()
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise draft_or_task_not_found()
        return row

    async def list_by_project(
        self, project_id: uuid.UUID | None, *, limit: int = 20
    ) -> list[TaskDraftRow]:
        stmt = self._scoped().order_by(TaskDraftRow.created_at.desc()).limit(limit)
        if project_id is not None:
            stmt = stmt.where(TaskDraftRow.project_id == project_id)
        return await self.list_all(stmt)

    async def expired_before(self, moment: datetime) -> list[TaskDraftRow]:
        stmt = (
            self._scoped()
            .where(TaskDraftRow.status.in_(("generated", "edited")))
            .where(TaskDraftRow.expires_at <= moment)
        )
        return await self.list_all(stmt)

    # ---- 追加：草案分页列表（补齐 docs/26 §前端契约需要的列表读接口） ----

    async def page_drafts(
        self,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[TaskDraftRow], int]:
        """草案分页：按 `updated_at` 倒序（最近编辑在前），`status` 为空即不过滤。

        排序口径与 `list_by_project`（`created_at` 倒序）不同，因为列表页要求
        「最近改过的草案在最前」；同毫秒时用 `id` 兜底，保证分页稳定。
        """
        stmt = self._scoped().order_by(TaskDraftRow.updated_at.desc(), TaskDraftRow.id)
        if status:
            stmt = stmt.where(TaskDraftRow.status == status)
        return await self.page(stmt, page=page, page_size=page_size)


__all__ = [
    "AgentRunRepository",
    "AgentToolCallRepository",
    "TaskDraftRepository",
    "TaskDraftRow",
]

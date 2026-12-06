"""协作域 Repository：会议、待办、决策（docs/19 §19.3）。

约定：
- 所有读写都经 `BaseRepository._scoped()` 收敛到当前 Workspace，跨 Workspace
  的 id 一律查不到，由 `require()` 统一转成 404；
- 列表排序在 SQL 层显式固定（含 NULL 位置与次级排序），保证同一份数据
  多次查询顺序一致，便于确定性规则抽取与幂等重建。
"""
from __future__ import annotations

import uuid
from typing import Any, TypeVar

from sqlalchemy import Select, func, select

from ..models.base import Base
from ..models.collab import ActionItem, Decision, Meeting
from .base import BaseRepository

M = TypeVar("M", bound=Base)


class _CollabRepository(BaseRepository[M]):
    """协作域通用能力：取回 server_default / onupdate 生成的列值。"""

    async def refresh(self, obj: M) -> M:
        """重新从库里读一次实例，避免访问过期属性触发隐式 IO。"""
        await self.session.refresh(obj)
        return obj

    async def delete_by_meeting(self, meeting_id: uuid.UUID) -> None:
        """删掉某场会议下的全部子记录（结构化重建前清理，顺序由子类固定）。"""
        for row in await self.list_by_meeting(meeting_id):  # type: ignore[attr-defined]
            await self.delete(row)


class MeetingRepository(_CollabRepository[Meeting]):
    """会议仓储。"""

    model = Meeting

    def filtered(self, *, status: str | None = None, project_id: uuid.UUID | None = None) -> Select[Any]:
        """按状态/项目过滤，未指定 held_at 的会议排在最后。"""
        stmt = self._scoped()
        if status:
            stmt = stmt.where(Meeting.status == status)
        if project_id is not None:
            stmt = stmt.where(Meeting.project_id == project_id)
        return stmt.order_by(Meeting.held_at.is_(None), Meeting.held_at.desc(), Meeting.created_at.desc())

    async def page_filtered(
        self,
        *,
        status: str | None = None,
        project_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Meeting], int]:
        """分页查询会议列表。"""
        return await self.page(self.filtered(status=status, project_id=project_id), page=page, page_size=page_size)


class ActionItemRepository(_CollabRepository[ActionItem]):
    """待办仓储。"""

    model = ActionItem

    def filtered(
        self,
        *,
        owner_id: uuid.UUID | None = None,
        status: str | None = None,
        project_id: uuid.UUID | None = None,
    ) -> Select[Any]:
        """按责任人/状态/项目过滤，截止日期升序、无截止日期的排最后。"""
        stmt = self._scoped()
        if owner_id is not None:
            stmt = stmt.where(ActionItem.owner_id == owner_id)
        if status:
            stmt = stmt.where(ActionItem.status == status)
        if project_id is not None:
            stmt = stmt.where(ActionItem.project_id == project_id)
        return stmt.order_by(
            ActionItem.due_date.is_(None), ActionItem.due_date.asc(), ActionItem.created_at.asc(), ActionItem.title.asc()
        )

    async def page_filtered(
        self,
        *,
        owner_id: uuid.UUID | None = None,
        status: str | None = None,
        project_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[ActionItem], int]:
        """分页查询待办列表。"""
        stmt = self.filtered(owner_id=owner_id, status=status, project_id=project_id)
        return await self.page(stmt, page=page, page_size=page_size)

    async def list_by_meeting(self, meeting_id: uuid.UUID) -> list[ActionItem]:
        """列出某场会议下的全部待办（顺序固定）。"""
        stmt = (
            self._scoped()
            .where(ActionItem.meeting_id == meeting_id)
            .order_by(ActionItem.created_at.asc(), ActionItem.title.asc())
        )
        return await self.list_all(stmt)

    async def counts_by_meeting(self, meeting_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """按会议批量统计待办数，避免列表页逐条 COUNT。"""
        if not meeting_ids:
            return {}
        stmt = (
            select(ActionItem.meeting_id, func.count())
            .where(ActionItem.workspace_id == self.workspace_id, ActionItem.meeting_id.in_(meeting_ids))
            .group_by(ActionItem.meeting_id)
        )
        rows = (await self.session.execute(stmt)).all()
        return {row[0]: int(row[1]) for row in rows if row[0] is not None}


class DecisionRepository(_CollabRepository[Decision]):
    """决策仓储。"""

    model = Decision

    def filtered(
        self,
        *,
        meeting_id: uuid.UUID | None = None,
        status: str | None = None,
        project_id: uuid.UUID | None = None,
    ) -> Select[Any]:
        """按会议/状态/项目过滤，已决时间倒序、未决的排最后。"""
        stmt = self._scoped()
        if meeting_id is not None:
            stmt = stmt.where(Decision.meeting_id == meeting_id)
        if status:
            stmt = stmt.where(Decision.status == status)
        if project_id is not None:
            stmt = stmt.where(Decision.project_id == project_id)
        return stmt.order_by(
            Decision.decided_at.is_(None), Decision.decided_at.desc(), Decision.created_at.desc(), Decision.statement.asc()
        )

    async def page_filtered(
        self,
        *,
        meeting_id: uuid.UUID | None = None,
        status: str | None = None,
        project_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Decision], int]:
        """分页查询决策列表。"""
        stmt = self.filtered(meeting_id=meeting_id, status=status, project_id=project_id)
        return await self.page(stmt, page=page, page_size=page_size)

    async def list_by_meeting(self, meeting_id: uuid.UUID) -> list[Decision]:
        """列出某场会议下的全部决策（顺序固定）。"""
        stmt = (
            self._scoped()
            .where(Decision.meeting_id == meeting_id)
            .order_by(Decision.created_at.asc(), Decision.statement.asc())
        )
        return await self.list_all(stmt)

    async def counts_by_meeting(self, meeting_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """按会议批量统计决策数，避免列表页逐条 COUNT。"""
        if not meeting_ids:
            return {}
        stmt = (
            select(Decision.meeting_id, func.count())
            .where(Decision.workspace_id == self.workspace_id, Decision.meeting_id.in_(meeting_ids))
            .group_by(Decision.meeting_id)
        )
        rows = (await self.session.execute(stmt)).all()
        return {row[0]: int(row[1]) for row in rows if row[0] is not None}

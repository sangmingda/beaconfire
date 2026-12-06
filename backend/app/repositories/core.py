"""核心域仓储：用户 / Workspace / 成员 / 项目（docs/19 §19.3.1）。"""
from __future__ import annotations

import uuid

from sqlalchemy import select

from ..models.core import Project, User, Workspace, WorkspaceMember
from .base import BaseRepository


class UserRepository(BaseRepository[User]):
    """用户表无 workspace_id，按邮箱查是唯一入口（登录与种子）。"""

    model = User
    has_workspace = False

    async def by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_or_create(self, *, email: str, display_name: str, avatar_url: str | None = None) -> User:
        user = await self.by_email(email)
        if user is not None:
            return user
        user = User(email=email, display_name=display_name, avatar_url=avatar_url)
        return await self.insert(user)


class WorkspaceRepository(BaseRepository[Workspace]):
    """Workspace 自身按 slug 定位；跨租户读只发生在登录与 slug 解析阶段。"""

    model = Workspace
    has_workspace = False

    async def by_slug(self, slug: str) -> Workspace | None:
        stmt = select(Workspace).where(Workspace.slug == slug, Workspace.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_for_user(self, user_id: uuid.UUID) -> list[Workspace]:
        stmt = (
            select(Workspace)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user_id, Workspace.deleted_at.is_(None))
            .order_by(Workspace.created_at)
        )
        return list((await self.session.execute(stmt)).scalars().all())


class WorkspaceMemberRepository(BaseRepository[WorkspaceMember]):
    model = WorkspaceMember

    async def by_user(self, user_id: uuid.UUID) -> WorkspaceMember | None:
        stmt = self._scoped().where(WorkspaceMember.user_id == user_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_members(self) -> list[WorkspaceMember]:
        stmt = self._scoped().order_by(WorkspaceMember.joined_at)
        return await self.list_all(stmt)

    async def user_map(self) -> dict[uuid.UUID, User]:
        """成员 → 用户，供「负责人」字段解析显示名（避免逐行查库）。"""
        stmt = (
            select(User)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == self.workspace_id)
        )
        return {u.id: u for u in (await self.session.execute(stmt)).scalars().all()}


class ProjectRepository(BaseRepository[Project]):
    model = Project

    async def by_code(self, code: str) -> Project | None:
        stmt = self._scoped().where(Project.code == code)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_by_status(self, status: str | None = None) -> list[Project]:
        stmt = self._scoped().order_by(Project.code)
        if status is not None:
            stmt = stmt.where(Project.status == status)
        return await self.list_all(stmt)

    async def code_map(self) -> dict[uuid.UUID, str]:
        return {p.id: p.code for p in await self.list_all()}

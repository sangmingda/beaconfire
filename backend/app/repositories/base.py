"""Repository 基类：Workspace 隔离的唯一入口（docs/19 §19.3、§19.4）。

硬规则：
- 只有 repository 层接触 `Session`；
- 读查询一律经 `_scoped()`，`insert()` 一律覆写 `workspace_id`（忽略客户端值）；
- `workspace_id` 为 None 时直接抛错，绝不返回全量。
"""
from __future__ import annotations

import uuid
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.clock import get_clock
from ..models.base import Base

M = TypeVar("M", bound=Base)


class RepositoryError(RuntimeError):
    pass


class BaseRepository(Generic[M]):
    model: type[M]
    has_workspace: bool = True

    def __init__(self, session: AsyncSession, workspace_id: uuid.UUID) -> None:
        if workspace_id is None:
            raise RepositoryError("Repository 必须绑定 workspace_id，禁止跨租户查询")
        self.session = session
        self.workspace_id = workspace_id

    # ---- 查询构造 ----
    def _scoped(self) -> Select[Any]:
        stmt = select(self.model)
        if self.has_workspace:
            stmt = stmt.where(self.model.workspace_id == self.workspace_id)  # type: ignore[attr-defined]
        if hasattr(self.model, "deleted_at"):
            stmt = stmt.where(self.model.deleted_at.is_(None))  # type: ignore[attr-defined]
        return stmt

    async def get(self, obj_id: uuid.UUID) -> M | None:
        stmt = self._scoped().where(self.model.id == obj_id)  # type: ignore[attr-defined]
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def require(self, obj_id: uuid.UUID) -> M:
        obj = await self.get(obj_id)
        if obj is None:
            from ..core.errors import not_found

            raise not_found(f"{self.model.__name__} 不存在")
        return obj

    async def list_all(self, stmt: Select[Any] | None = None, *, limit: int | None = None) -> list[M]:
        query = stmt if stmt is not None else self._scoped()
        if limit is not None:
            query = query.limit(limit)
        return list((await self.session.execute(query)).scalars().all())

    async def count(self, stmt: Select[Any] | None = None) -> int:
        # 直接执行聚合，不要在外面再套一层 count(*)：
        # 内层无 GROUP BY 的聚合永远只返回 1 行，套两层会让 total 恒为 1。
        query = stmt if stmt is not None else self._scoped()
        counted = query.with_only_columns(func.count()).order_by(None)
        return int((await self.session.execute(counted)).scalar_one())

    async def page(
        self, stmt: Select[Any] | None = None, *, page: int = 1, page_size: int = 20
    ) -> tuple[list[M], int]:
        query = stmt if stmt is not None else self._scoped()
        total = await self.count(query)
        rows = await self.list_all(query.offset((page - 1) * page_size).limit(page_size))
        return rows, total

    # ---- 写入 ----
    def _assign_scope(self, obj: M) -> M:
        if self.has_workspace:
            setattr(obj, "workspace_id", self.workspace_id)
        return obj

    async def insert(self, obj: M) -> M:
        self._assign_scope(obj)
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def save(self, obj: M) -> M:
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def delete(self, obj: M) -> None:
        await self.session.delete(obj)
        await self.session.flush()

    async def soft_delete(self, obj: M) -> M:
        setattr(obj, "deleted_at", get_clock().now())
        return await self.save(obj)

    async def commit(self) -> None:
        """让「失败也要留痕」的状态立刻落库。

        `get_session()` 走 `session_scope()`，只在正常返回时提交、异常时回滚；
        而 `sync_failed`（docs/21 §21.5）必须在抛 40008 之后仍能被读到，所以由
        服务层经仓储显式提交一次，而不是把 `AsyncSession` 交给服务层。
        """
        await self.session.commit()

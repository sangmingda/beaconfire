"""记忆域 Repository（docs/19 §19.3、docs/24 §24.4）。

硬规则沿用 `BaseRepository`：只有本层接触 `AsyncSession`，读查询一律走 `_scoped()`
（Workspace 过滤下沉到 SQL，docs/24 §24.9），写入一律由 `insert()` 覆写 `workspace_id`。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Select

from ..models.memory import MemoryItem, MemorySource
from .base import BaseRepository


class MemoryItemRepository(BaseRepository[MemoryItem]):
    """`memory.memory_items` 的仓储：去重查询、分页列表、软失效。"""

    model = MemoryItem
    has_workspace = True

    def _active_scope(self) -> Select[Any]:
        """未失效的条目（去重口径：同 Workspace 内 `status != 'invalidated'`）。"""
        return self._scoped().where(MemoryItem.status != "invalidated")

    async def by_content_hash(self, content_hash: str) -> MemoryItem | None:
        """按正文哈希取未失效条目，用于写入幂等（docs/24 §24.4.2）。

        PG 侧应为之配合部分唯一索引；SQLite 侧以「查询 + 首次写入」保证同一效果，
        因此这里必须是 Workspace 内的查询而不是依赖库级唯一约束。
        """
        stmt = (
            self._active_scope()
            .where(MemoryItem.content_hash == content_hash)
            .order_by(MemoryItem.created_at.asc(), MemoryItem.id.asc())
        )
        return (await self.session.execute(stmt)).scalars().first()

    async def list_items(
        self,
        *,
        memory_type: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[MemoryItem], int]:
        """分页列表；`status` 缺省只看 `active`，显式传 `invalidated` 可查失效记录。"""
        stmt = self._scoped().where(MemoryItem.status == (status or "active"))
        if memory_type:
            stmt = stmt.where(MemoryItem.memory_type == memory_type)
        stmt = stmt.order_by(MemoryItem.created_at.desc(), MemoryItem.id.desc())
        return await self.page(stmt, page=page, page_size=page_size)

    async def invalidate(self, item: MemoryItem, *, reason: str, at: datetime) -> MemoryItem:
        """软失效（docs/24 §24.5.1）：只改状态与失效时间，绝不删除行。

        已失效的直接原样返回，重复调用不再覆盖 `invalidated_at`（幂等）。
        """
        if item.status != "invalidated":
            item.status = "invalidated"
            item.invalidated_at = at
            item.invalidated_reason = reason
            item.updated_at = at
            await self.save(item)
        # `updated_at` 带 `onupdate=func.now()`，flush 后该列可能被置为过期；
        # 异步会话里在对象上直接读会抛 MissingGreenlet，因此统一回读一次。
        await self.session.refresh(item)
        return item


class MemorySourceRepository(BaseRepository[MemorySource]):
    """`memory.memory_sources` 的仓储：按记忆条目批量取来源（docs/24 §24.4.4）。"""

    model = MemorySource
    has_workspace = True

    async def by_item_ids(self, item_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[MemorySource]]:
        """一次查询取回多条记忆的来源，避免列表页 N+1。"""
        if not item_ids:
            return {}
        stmt = (
            self._scoped()
            .where(MemorySource.memory_item_id.in_(item_ids))
            .order_by(MemorySource.created_at.asc(), MemorySource.id.asc())
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        grouped: dict[uuid.UUID, list[MemorySource]] = {}
        for row in rows:
            grouped.setdefault(row.memory_item_id, []).append(row)
        return grouped
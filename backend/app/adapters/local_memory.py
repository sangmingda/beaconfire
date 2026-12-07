"""demo 模式的记忆适配器：用 `memory.memory_items` 冒充 Mem0。

live 模式下 Mem0 负责长期语义记忆与向量检索；demo 模式没有 Mem0，因此本实现用
「正文哈希去重 + 字符 bigram 重叠度打分」给出确定性、可解释的检索结果，
并保持 `MemoryAdapter` 协议不变（docs/24 §24.4）。
"""
from __future__ import annotations

import hashlib
import re
import uuid
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.clock import get_clock
from ..core.config import get_settings
from ..models.memory import MemoryItem, MemorySource
from .protocols import MemoryHit, MemorySearchResult

_WS = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """归一化：折叠空白、去首尾空白。服务层与种子必须用同一口径。"""
    return _WS.sub(" ", text).strip()


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def _tokens(text: str) -> Counter[str]:
    """中文按字符 bigram、英文/数字按词切分，避免引入分词依赖。"""
    normalized = normalize_text(text).lower()
    grams: Counter[str] = Counter()
    words = re.findall(r"[a-z0-9_]+", normalized)
    grams.update(words)
    han = re.sub(r"[^\u4e00-\u9fff]", "", normalized)
    grams.update(han[i : i + 2] for i in range(max(len(han) - 1, 0)))
    return grams


def _overlap(query: Counter[str], doc: Counter[str]) -> float:
    if not query or not doc:
        return 0.0
    shared = sum(min(c, doc[t]) for t, c in query.items())
    return round(shared / sum(query.values()), 4)


class LocalMemoryStore:
    """基于 PostgreSQL / SQLite 的 `MemoryAdapter` 实现（`MEMORY_BACKEND=local`）。"""

    name = "local"
    model = "local-memory/v1"

    def __init__(self, session: AsyncSession, workspace_id: uuid.UUID) -> None:
        self.session = session
        self.workspace_id = workspace_id
        self.settings = get_settings()

    async def _active_items(self) -> list[MemoryItem]:
        stmt = (
            select(MemoryItem)
            .where(
                MemoryItem.workspace_id == self.workspace_id,
                MemoryItem.status == "active",
            )
            .order_by(MemoryItem.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def add(self, *, workspace_id: uuid.UUID, text: str, metadata: dict[str, Any]) -> uuid.UUID:
        digest = content_hash(text)
        stmt = select(MemoryItem).where(
            MemoryItem.workspace_id == self.workspace_id,
            MemoryItem.content_hash == digest,
            MemoryItem.status != "invalidated",
        )
        existing = (await self.session.execute(stmt)).scalars().first()
        if existing is not None:
            # 去重：同 Workspace 内活跃记忆的正文哈希唯一（PG 侧是部分唯一索引）。
            return existing.id

        item = MemoryItem(
            workspace_id=self.workspace_id,
            project_id=metadata.get("project_id"),
            memory_type=str(metadata.get("memory_type") or "fact"),
            content=normalize_text(text),
            content_hash=digest,
            importance=metadata.get("importance", 0.5),
            confidence=metadata.get("confidence", 0.5),
            metadata_={k: v for k, v in metadata.items() if k not in {"project_id", "memory_type"}},
            status="active",
            review_status=str(metadata.get("review_status") or "approved"),
        )
        self.session.add(item)
        await self.session.flush()

        for source in metadata.get("sources") or []:
            self.session.add(
                MemorySource(
                    workspace_id=self.workspace_id,
                    memory_item_id=item.id,
                    source_type=str(source.get("type") or "manual"),
                    source_id=source.get("id"),
                    label=str(source.get("label") or source.get("type") or "manual"),
                )
            )
        await self.session.flush()
        return item.id

    async def search(
        self, *, workspace_id: uuid.UUID, query: str, top_k: int = 10
    ) -> MemorySearchResult:
        top_k = max(1, min(int(top_k), self.settings.memory_top_k_max))
        q = _tokens(query)
        hits: list[MemoryHit] = []
        for item in await self._active_items():
            score = _overlap(q, _tokens(item.content))
            if score <= 0:
                continue
            hits.append(
                MemoryHit(
                    memory_id=item.id,
                    content=item.content,
                    score=score,
                    importance=float(item.importance),
                    memory_type=item.memory_type,
                    metadata=dict(item.metadata_ or {}),
                    confidence=float(item.confidence or 0.5),
                    created_at=item.created_at,
                )
            )
        hits.sort(key=lambda h: (-h.score, -h.importance))
        return MemorySearchResult(items=hits[:top_k], degraded=False, total=len(hits))

    async def get(self, *, workspace_id: uuid.UUID, memory_id: uuid.UUID) -> MemoryHit | None:
        stmt = select(MemoryItem).where(
            MemoryItem.workspace_id == self.workspace_id, MemoryItem.id == memory_id
        )
        item = (await self.session.execute(stmt)).scalar_one_or_none()
        if item is None:
            return None
        return MemoryHit(
            memory_id=item.id,
            content=item.content,
            score=1.0 if item.status == "active" else 0.0,
            importance=float(item.importance),
            memory_type=item.memory_type,
            metadata=dict(item.metadata_ or {}),
            confidence=float(item.confidence or 0.5),
            created_at=item.created_at,
        )

    async def invalidate(self, *, workspace_id: uuid.UUID, memory_id: uuid.UUID, reason: str) -> None:
        stmt = select(MemoryItem).where(
            MemoryItem.workspace_id == self.workspace_id, MemoryItem.id == memory_id
        )
        item = (await self.session.execute(stmt)).scalar_one_or_none()
        if item is None or item.status == "invalidated":
            return
        item.status = "invalidated"
        item.invalidated_at = get_clock().now()
        item.invalidated_reason = reason
        await self.session.flush()

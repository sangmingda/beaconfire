"""记忆服务（docs/24 §24.4）：写入去重、检索、软失效。

分层约束：
- 只依赖 `MemoryAdapter` / `MemoryItemRepository` 两个抽象，不接触 `AsyncSession`；
- 时间一律取自注入的 `Clock`，便于固定时钟下复现；
- 归一化与哈希必须与 `app/adapters/local_memory.py` 逐字节一致（`tests/test_memory.py`
  有对拍用例）。这里不 import 具体适配器，避免服务层耦合实现。
"""
from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any

from pydantic import ValidationError

from ..adapters.protocols import MemoryAdapter, MemoryHit
from ..core.clock import Clock
from ..core.config import Settings
from ..core.errors import not_found, validation
from ..models.memory import MemoryItem, MemorySource
from ..repositories.memory import MemoryItemRepository, MemorySourceRepository
from ..schemas.common import SourceRef
from ..schemas.memory import (
    MemoryDataQuality,
    MemoryHitDTO,
    MemoryItemDTO,
    MemoryListQuery,
    MemorySearchRequest,
    MemorySearchResponse,
    MemoryWriteRequest,
)

_WS = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """归一化：折叠连续空白并去首尾空白（与 local_memory 同口径，docs/24 §24.4.2）。"""
    return _WS.sub(" ", text).strip()


def content_hash(text: str) -> str:
    """正文哈希：`sha256(normalize(text))`，去重键（docs/24 §24.4.2）。"""
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def _sources(meta: dict[str, Any]) -> list[SourceRef]:
    """从 metadata 还原来源引用，非法项静默跳过（不因脏数据阻塞读）。"""
    raw = meta.get("sources")
    candidates: list[Any] = list(raw) if isinstance(raw, list) else []
    if not candidates and isinstance(meta.get("source"), dict):
        candidates = [meta["source"]]
    out: list[SourceRef] = []
    for item in candidates:
        if not isinstance(item, dict):
            continue
        try:
            out.append(SourceRef.model_validate(item))
        except ValidationError:
            continue
    return out


def _source_refs(rows: list[Any] | None, meta: dict[str, Any]) -> list[SourceRef]:
    """优先用 `memory.memory_sources` 表（事实来源），无行时回退 metadata（历史数据兼容）。"""
    out: list[SourceRef] = []
    for row in rows or []:
        try:
            out.append(
                SourceRef(
                    type=row.source_type,
                    id=str(row.source_id) if row.source_id else None,
                    label=row.label,
                )
            )
        except ValidationError:
            continue
    return out or _sources(meta)


def review_status_for(memory_type: str, importance: float) -> str:
    """复核状态（docs/24 §24.4.5）：重要度高或决策类进人工复核，其余自动通过。

    库级 CHECK 没有 docs 里的 `auto`，故自动通过记为 `approved`。
    """
    return "pending" if importance >= 0.8 or memory_type == "decision" else "approved"


class MemoryService:
    """记忆读写编排。"""

    def __init__(
        self,
        items: MemoryItemRepository,
        sources: MemorySourceRepository,
        memory: MemoryAdapter,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self.items = items
        self.sources = sources
        self.memory = memory
        self.clock = clock
        self.settings = settings

    # ---- 写 ----
    async def write(self, req: MemoryWriteRequest) -> tuple[MemoryItemDTO, bool]:
        """写入记忆，返回 `(DTO, 是否命中已有条目)`。

        同 Workspace 内未失效条目的正文哈希相同即视为同一条记忆：直接返回既有记录，
        不报错、不重复落库（docs/24 §24.4.2 幂等）。
        """
        digest = content_hash(req.content)
        existing = await self.items.by_content_hash(digest)
        if existing is not None:
            await self._index(existing)
            return self._to_dto(existing), True

        now = self.clock.now()
        item = MemoryItem(
            workspace_id=self.items.workspace_id,
            project_id=req.project_id,
            memory_type=req.memory_type,
            content=normalize_text(req.content),
            content_hash=digest,
            importance=round(float(req.importance), 3),
            confidence=round(float(req.confidence), 3),
            metadata_=self._metadata(req),
            status="active",
            review_status=review_status_for(req.memory_type, float(req.importance)),
            created_at=now,
            updated_at=now,
        )
        item = await self.items.insert(item)
        await self._index(item)
        return self._to_dto(item), False

    async def _index(self, item: MemoryItem) -> None:
        """交给记忆后端建索引；demo 适配器按正文哈希幂等，重复调用不会产生第二行。"""
        await self.memory.add(
            workspace_id=self.items.workspace_id,
            text=item.content,
            metadata={
                "memory_type": item.memory_type,
                "project_id": item.project_id,
                "importance": float(item.importance),
                "confidence": float(item.confidence),
                "review_status": item.review_status,
            },
        )

    @staticmethod
    def _metadata(req: MemoryWriteRequest) -> dict[str, Any]:
        meta: dict[str, Any] = dict(req.metadata or {})
        if req.source is not None:
            meta["source"] = req.source.model_dump(mode="json")
        return meta

    # ---- 读 ----
    async def get(self, memory_id: uuid.UUID) -> MemoryItemDTO:
        item = await self.items.get(memory_id)
        if item is None:
            raise not_found("记忆不存在")
        return self._to_dto(item, (await self.sources.by_item_ids([item.id])).get(item.id, []))

    async def list_items(self, query: MemoryListQuery) -> tuple[list[MemoryItemDTO], int]:
        rows, total = await self.items.list_items(
            memory_type=query.memory_type,
            status=query.status,
            page=query.page,
            page_size=query.page_size,
        )
        grouped = await self.sources.by_item_ids([row.id for row in rows])
        return [self._to_dto(row, grouped.get(row.id, [])) for row in rows], total

    async def search(self, req: MemorySearchRequest) -> MemorySearchResponse:
        """语义/关键词检索；无命中时显式标记数据不足，绝不编造（docs/24 §24.4.6）。"""
        cap = int(self.settings.memory_top_k_max)
        if req.top_k > cap:
            # 契约要求 10001，而 pydantic 层不设 le 上限，避免被 422 抢先拦截。
            raise validation("top_k 超过上限", top_k=req.top_k, max=cap)

        result = await self.memory.search(
            workspace_id=self.items.workspace_id,
            query=req.query,
            top_k=req.top_k,
        )
        # 命中条目同样挂真实来源（memory_sources），与列表页口径一致；无行时回退适配器信息。
        grouped = await self.sources.by_item_ids([hit.memory_id for hit in result.items])
        hits = [
            self._to_hit(hit, grouped.get(hit.memory_id, []))
            for hit in result.items
        ]
        return MemorySearchResponse(
            items=hits,
            total=int(result.total or len(hits)),
            degraded=bool(result.degraded),
            top_k=req.top_k,
            data_quality=self._quality(hits, degraded=bool(result.degraded)),
        )

    @staticmethod
    def _quality(hits: list[MemoryHitDTO], *, degraded: bool) -> MemoryDataQuality:
        if not hits:
            return MemoryDataQuality(
                level="unknown",
                missing=["memory_hits"],
                notes=["记忆库中没有与 query 匹配的条目，返回空数组"],
                insufficient=True,
            )
        if degraded:
            return MemoryDataQuality(
                level="low",
                notes=["记忆检索降级：结果可能不完整"],
                insufficient=False,
            )
        return MemoryDataQuality(level="high")

    # ---- 失效 ----
    async def invalidate(self, memory_id: uuid.UUID, reason: str = "manual") -> MemoryItemDTO:
        """软失效：置 `invalidated` 并同步记忆后端；重复调用幂等成功（docs/24 §24.5.1）。"""
        item = await self.items.get(memory_id)
        if item is None:
            raise not_found("记忆不存在")
        # 先落库、再同步记忆后端：反过来的话适配器 flush 会把 `updated_at` 置为过期，
        # 异步会话里回读该列就会炸 MissingGreenlet。
        item = await self.items.invalidate(item, reason=reason, at=self.clock.now())
        await self.memory.invalidate(
            workspace_id=self.items.workspace_id,
            memory_id=memory_id,
            reason=reason,
        )
        return self._to_dto(item)

    # ---- 映射 ----
    def _to_dto(self, item: MemoryItem, sources: list[MemorySource] | None = None) -> MemoryItemDTO:
        meta = dict(item.metadata_ or {})
        return MemoryItemDTO(
            id=item.id,
            workspace_id=item.workspace_id,
            project_id=item.project_id,
            memory_type=item.memory_type,
            content=item.content,
            normalized_text=normalize_text(item.content),
            content_hash=item.content_hash,
            importance=float(item.importance),
            confidence=float(item.confidence),
            status=item.status,
            review_status=item.review_status,
            supersedes_id=item.supersedes_id,
            sources=_source_refs(sources, meta),
            metadata=meta,
            valid_from=item.created_at,
            valid_to=item.invalidated_at,
            invalidated_at=item.invalidated_at,
            invalidated_reason=item.invalidated_reason,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

    @staticmethod
    def _to_hit(hit: MemoryHit, sources: list[MemorySource] | None = None) -> MemoryHitDTO:
        refs = _source_refs(sources, dict(hit.metadata or {}))
        return MemoryHitDTO(
            memory_id=hit.memory_id,
            content=hit.content,
            score=max(0.0, min(float(hit.score), 1.0)),
            importance=float(hit.importance),
            memory_type=hit.memory_type,
            source=(
                refs[0]
                if refs
                else SourceRef(type="memory_item", id=str(hit.memory_id), label=hit.memory_type)
            ),
            metadata=dict(hit.metadata or {}),
            confidence=float(hit.confidence),
            created_at=hit.created_at,
        )

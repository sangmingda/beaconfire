"""适配器工厂：按配置装配 LLM / Memory / Plane 实现（docs/18 §18.12）。

业务层只依赖 `protocols.py` 里的三个 Protocol，本模块是唯一的「选择实现」处：
- `LLM_BACKEND=rule` → `RuleBasedProvider`（离线确定性）
- `MEMORY_BACKEND=local` → `LocalMemoryStore`（基于 memory_items）
- `PLANE_BACKEND=local` → `LocalPlaneAdapter`（基于 external_objects 快照）
切到 live 只需把配置改成 `litellm` / `mem0` / `plane`，并注册对应实现。
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings
from ..core.errors import dependency_unavailable
from .protocols import LLMProvider, MemoryAdapter, PlaneConnector


def build_llm(settings: Settings) -> LLMProvider:
    backend = (settings.llm_backend or "rule").lower()
    if backend == "rule":
        from .llm_rule import RuleBasedProvider

        return RuleBasedProvider()
    raise dependency_unavailable(f"LLM_BACKEND={backend} 尚未接入实现（可选：rule）")


def build_plane(session: AsyncSession, workspace_id: uuid.UUID, settings: Settings) -> PlaneConnector:
    backend = (settings.plane_backend or "local").lower()
    if backend == "local":
        from .local_plane import LocalPlaneAdapter

        return LocalPlaneAdapter(session, workspace_id)
    raise dependency_unavailable(f"PLANE_BACKEND={backend} 尚未接入实现（可选：local）")


def build_memory(session: AsyncSession, workspace_id: uuid.UUID, settings: Settings) -> MemoryAdapter:
    backend = (settings.memory_backend or "local").lower()
    if backend == "local":
        from .local_memory import LocalMemoryStore

        return LocalMemoryStore(session, workspace_id)
    raise dependency_unavailable(f"MEMORY_BACKEND={backend} 尚未接入实现（可选：local）")

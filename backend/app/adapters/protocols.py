"""三个外部适配器协议（docs/18 §18.12）。

所有对 Mem0 / Plane / LiteLLM 的访问都必须走这里的 Protocol，
业务层只依赖协议，不依赖具体实现，从而支持 live / demo 双模式切换。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

LLMPurpose = Literal[
    "task_breakdown",
    "meeting_minutes",
    "memory_extract",
    "dashboard_query",
    "risk_narrative",
]


@dataclass(slots=True)
class LLMResult:
    text: str
    data: dict[str, Any] | None
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    degraded: bool = False


@dataclass(slots=True)
class MemoryHit:
    memory_id: uuid.UUID
    content: str
    score: float
    importance: float
    memory_type: str
    metadata: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.5
    created_at: datetime | None = None


@dataclass(slots=True)
class MemorySearchResult:
    items: list[MemoryHit]
    degraded: bool = False
    total: int = 0


@dataclass(slots=True)
class PlaneProject:
    external_id: str
    name: str
    identifier: str
    status: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PlaneTask:
    external_id: str
    title: str
    project_external_id: str
    external_key: str | None = None
    status: str = "todo"
    assignee: str | None = None
    due_date: str | None = None
    estimate_days: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TaskWriteDTO:
    """写入 Plane 的任务。`external_key` 决定幂等：同名键只建一次。"""

    title: str
    project_external_id: str
    external_key: str
    description: str | None = None
    assignee: str | None = None
    due_date: str | None = None
    estimate_days: float | None = None


@runtime_checkable
class LLMProvider(Protocol):
    async def complete(
        self,
        *,
        purpose: LLMPurpose,
        messages: list[dict[str, str]],
        json_schema: dict[str, Any] | None = None,
        timeout_s: float = 30.0,
        temperature: float = 0.2,
    ) -> LLMResult: ...


@runtime_checkable
class MemoryAdapter(Protocol):
    async def add(self, *, workspace_id: uuid.UUID, text: str, metadata: dict[str, Any]) -> uuid.UUID: ...

    async def search(
        self, *, workspace_id: uuid.UUID, query: str, top_k: int = 10
    ) -> MemorySearchResult: ...

    async def get(self, *, workspace_id: uuid.UUID, memory_id: uuid.UUID) -> MemoryHit | None: ...

    async def invalidate(self, *, workspace_id: uuid.UUID, memory_id: uuid.UUID, reason: str) -> None: ...


@runtime_checkable
class PlaneConnector(Protocol):
    async def list_projects(self, *, workspace_id: uuid.UUID) -> list[PlaneProject]: ...

    async def list_tasks(self, *, workspace_id: uuid.UUID, project_external_id: str) -> list[PlaneTask]: ...

    async def get_task(self, *, workspace_id: uuid.UUID, external_id: str) -> PlaneTask | None: ...

    async def create_tasks(self, *, workspace_id: uuid.UUID, tasks: list[TaskWriteDTO]) -> list[PlaneTask]: ...

    async def update_task(
        self, *, workspace_id: uuid.UUID, external_id: str, patch: dict[str, Any]
    ) -> PlaneTask: ...

"""记忆域 DTO（docs/24 §24.2.1）。

与库表（`app/models/memory.py`）的字段差异，均在此做映射而非改表：

- 库表没有 `normalized_text`：写入时已把归一化正文存进 `content`，故二者取值相同；
- 库表没有 `valid_from` / `valid_to`：分别映射 `created_at` 与 `invalidated_at`；
- `review_status` 的库级 CHECK 只允许 `pending/approved/rejected`（没有 docs 里的
  `auto`），因此本模块不暴露 `auto`，可自动通过的条目落 `approved`。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .common import ApiModel, DataQuality, SourceRef

MemoryType = Literal["user", "project", "decision", "experience", "technical", "task"]
MemoryStatus = Literal["active", "invalidated", "merged"]
ReviewStatus = Literal["pending", "approved", "rejected"]

MEMORY_TYPES: tuple[str, ...] = (
    "user",
    "project",
    "decision",
    "experience",
    "technical",
    "task",
)


class MemoryWriteRequest(ApiModel):
    """写入请求（docs/24 §24.2.1 `MemoryWriteRequest`）。"""

    content: str = Field(min_length=1, max_length=8000, description="原始正文，落库前按 §24.4.2 归一化")
    memory_type: MemoryType = Field(default="project", description="记忆类型，默认 project")
    project_id: uuid.UUID | None = Field(default=None, description="可选的归属项目")
    importance: float = Field(default=0.5, ge=0.0, le=1.0, description="重要度，参与排序与复核")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="置信度")
    source: SourceRef | None = Field(default=None, description="来源引用，写入 metadata.source")
    metadata: dict[str, Any] = Field(default_factory=dict, description="自由扩展字段")


class MemoryItemDTO(ApiModel):
    """记忆条目（docs/24 §24.2.1 `MemoryItemDTO`）。"""

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    memory_type: str
    content: str
    normalized_text: str
    content_hash: str
    importance: float = 0.5
    confidence: float = 0.5
    status: str
    review_status: str
    supersedes_id: uuid.UUID | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    invalidated_at: datetime | None = None
    invalidated_reason: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MemoryListQuery(ApiModel):
    """列表查询参数（docs/24 §24.3.1）。"""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    memory_type: MemoryType | None = None
    status: MemoryStatus | None = None


class MemorySearchRequest(ApiModel):
    """检索请求。`top_k` 的上限在服务层校验，超限报 `10001`。"""

    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=10, ge=1, description="返回条数，上限见 settings.memory_top_k_max")


class MemoryHitDTO(ApiModel):
    """检索命中（docs/24 §24.2.1 `MemorySearchHit` 的扁平化版本）。"""

    memory_id: uuid.UUID
    content: str
    score: float = Field(ge=0.0, description="归一化相关度，[0, 1]")
    importance: float = 0.5
    memory_type: str
    source: SourceRef | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    created_at: datetime | None = None


class MemoryDataQuality(DataQuality):
    """检索质量：无命中时置 `insufficient=True`，绝不编造内容（docs/22 §22.5）。"""

    insufficient: bool = False


class MemorySearchResponse(ApiModel):
    """检索响应。"""

    items: list[MemoryHitDTO] = Field(default_factory=list)
    total: int = 0
    degraded: bool = False
    top_k: int = 10
    data_quality: MemoryDataQuality = Field(default_factory=MemoryDataQuality)

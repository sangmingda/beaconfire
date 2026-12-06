"""统一 Pydantic 基类与通用结构（docs/18 §18.4、§18.5）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

SourceType = Literal[
    "plane_project",
    "plane_task",
    "plane_issue",
    "platform_project",
    "meeting",
    "action_item",
    "decision",
    "memory_item",
    "risk_snapshot",
    "alert",
    "agent_run",
    "user_input",
    "manual",
]


class ApiModel(BaseModel):
    """请求/响应模型基类：拒绝未知字段、自动去空白、禁止 naive datetime。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SourceRef(ApiModel):
    type: SourceType
    id: str | None = None
    label: str | None = None


class DataQuality(ApiModel):
    level: Literal["high", "medium", "low", "unknown"] = "high"
    missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class Trace(ApiModel):
    algorithm_version: str
    computed_at: datetime
    sources: list[SourceRef] = Field(default_factory=list)
    data_quality: DataQuality = Field(default_factory=DataQuality)


class Page(ApiModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    page_size: int = 20


class PageQuery(ApiModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    sort: str | None = None


class TimeWindow(ApiModel):
    start: datetime | None = None
    end: datetime | None = None


def page_params(page: int = 1, page_size: int = 20) -> tuple[int, int]:
    page = max(1, page)
    page_size = min(100, max(1, page_size))
    return page, page_size


def paginate(items: list[Any], total: int, page: int, page_size: int) -> dict[str, Any]:
    return {"items": items, "total": total, "page": page, "page_size": page_size}

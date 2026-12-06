"""核心域 DTO（M02）：Workspace / 成员 / 项目（docs/19 §19.2.1、§19.3）。

约定：
- 出参 `progress` 用 `float`（存库是 `Decimal(5,2)`），避免浮点累加误差；
- 时间字段由服务层统一补时区后传入，DTO 只声明 `datetime`，不强制 `AwareDatetime`
  （SQLite 不保存时区，直接要求 aware 会在本地测试里校验失败）；
- `DataQuality` 在 docs/18 §18.5 的 `DataQuality` 上增加 `insufficient` 布尔位，
  对应 docs/20 §20.5「缺数据用标记而非 0 冒充」的要求。
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import Field, computed_field

from .common import ApiModel

ProjectStatus = Literal["draft", "active", "paused", "completed", "archived"]
MemberRole = Literal["owner", "admin", "member", "viewer"]

#: 与 `models/core.py` 的 `ck_projects_status_allowed` 保持一致
PROJECT_STATUSES: tuple[str, ...] = ("draft", "active", "paused", "completed", "archived")


class DataQuality(ApiModel):
    """数据质量标记：缺什么就报什么，禁止用 0 或空列表冒充真实值。"""

    insufficient: bool = False
    level: Literal["high", "medium", "low", "unknown"] = "high"
    missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class WorkspaceCurrentDTO(ApiModel):
    """`GET /workspaces/current`：当前 Workspace 概览。"""

    id: uuid.UUID
    name: str
    slug: str
    owner_id: uuid.UUID
    timezone: str = "Asia/Shanghai"
    member_count: int = 0
    project_count: int = 0
    created_at: datetime


class MemberDTO(ApiModel):
    """只读成员视图：展示名 / 邮箱 / 角色（docs/19 §19.2.1 的成员 DTO）。"""

    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    display_name: str
    email: str
    role: MemberRole
    is_default: bool = False
    joined_at: datetime


class ProjectDTO(ApiModel):
    """项目视图：基础字段 + 任务统计（任务真值来自 Plane 任务快照）。"""

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: str
    name: str
    status: ProjectStatus
    progress: float = 0.0
    owner_id: uuid.UUID | None = None
    owner_name: str | None = None
    start_date: date | None = None
    due_date: date | None = None
    task_count: int = 0
    open_task_count: int = 0
    created_at: datetime
    updated_at: datetime
    data_quality: DataQuality = Field(default_factory=DataQuality)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def owner(self) -> str | None:
        """任务契约里列出的 `owner` 字段，等同成员展示名 `owner_name`。"""
        return self.owner_name

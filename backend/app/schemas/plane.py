"""Plane 集成域 DTO（docs/24 §24.2.3、§24.4.7—§24.4.10）。

`external_objects.object_type` 的库级 CHECK 只接受 `plane_project/plane_task/plane_issue`，
而 Plane 自身的事件里写的是 `project/task/issue`，因此入参放宽为 `WebhookObjectType`，
由服务层统一归一化到库内取值（见 `app/services/plane_sync.py`）。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .common import ApiModel

ObjectType = Literal["plane_project", "plane_task", "plane_issue"]
WebhookObjectType = Literal[
    "plane_project",
    "plane_task",
    "plane_issue",
    "project",
    "task",
    "issue",
]
WebhookStatus = Literal["processed", "duplicate", "failed", "received"]


class PlaneSyncRequest(ApiModel):
    """同步请求：不传 `project_external_id` 表示同步全部项目及其任务。"""

    project_external_id: str | None = Field(default=None, min_length=1, max_length=128)


class SyncReport(ApiModel):
    """同步结果统计（幂等 upsert 的 created/updated 便于观察重放行为）。"""

    projects_synced: int = 0
    tasks_synced: int = 0
    created: int = 0
    updated: int = 0
    project_external_id: str | None = None
    synced_at: datetime | None = None


class WebhookEventRequest(ApiModel):
    """Plane Webhook 载荷（契约字段子集，其余内容放 `payload`）。"""

    event_id: str = Field(min_length=1, max_length=128, description="平台侧事件 ID，用作幂等键")
    platform_id: uuid.UUID | None = Field(default=None, description="业务系统内的对象 ID")
    object_type: WebhookObjectType
    action: str = Field(min_length=1, max_length=64, description="created/updated/deleted 等")
    payload: dict[str, Any] = Field(default_factory=dict)


class WebhookAck(ApiModel):
    """Webhook 受理回执：重复投递不报错，用 `duplicate` 标记（docs/24 §24.4.8）。"""

    dedup_key: str
    event_id: str
    status: WebhookStatus
    duplicate: bool = False
    accepted: bool = True
    attempts: int = 0
    next_retry_at: datetime | None = None
    last_error: str | None = None


class ConnectorDTO(ApiModel):
    """连接器配置（只暴露非敏感字段，凭证走 `credential_ref` 引用）。"""

    id: uuid.UUID
    workspace_id: uuid.UUID
    provider: Literal["plane"]
    base_url: str | None = None
    status: str = "active"
    credential_ref: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RetryResult(ApiModel):
    """重试批次结果。"""

    retried: int = 0
    succeeded: int = 0
    failed: int = 0
    dead_lettered: int = 0
    event_ids: list[str] = Field(default_factory=list)

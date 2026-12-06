"""任务引擎 DTO（docs/21 §21.2.1—§21.2.2）。

字段名以 docs/21 为准：`27-alpha-testing.md` 里的 `duration_estimate` / `owner_suggestion`
分别对应本文件的 `SubtaskDraft.estimate_days` 与 `SubtaskDraft.owner_user_id`，
草案级的负责人建议列表是 `TaskDraft.owner_suggestions`。

`TaskDraftRequest.raw_text` 与 `remaining_effort` 故意不加 Field 约束：长度与区间校验
统一由服务层抛 `40009` / `40003`，避免 Pydantic 的 422 绕过统一响应包封（docs/18 §18.4）。
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import ApiModel, PageQuery, SourceRef, Trace


class DraftStatus(str, Enum):
    GENERATED = "generated"
    EDITED = "edited"
    CONFIRMED = "confirmed"
    SYNCED = "synced"
    SYNC_FAILED = "sync_failed"
    EXPIRED = "expired"


class Priority(str, Enum):
    """P0 紧急 / P1 高 / P2 中 / P3 低（docs/21 §21.4.6）。"""

    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class SubtaskStatus(str, Enum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    REMOVED = "removed"
    SYNCED = "synced"


class SyncState(str, Enum):
    PENDING = "pending"
    SYNCING = "syncing"
    SYNCED = "synced"
    FAILED = "failed"


class DependencyType(str, Enum):
    EXPLICIT = "explicit"
    SIMILAR = "similar"
    MANUAL = "manual"


class DurationSource(str, Enum):
    EXPLICIT = "explicit"
    DERIVED_FROM_SUBTASKS = "derived_from_subtasks"


# ---- 请求 ----


class TaskDraftRequest(ApiModel):
    raw_text: str
    project_id: uuid.UUID
    planned_finish: date | None = None
    remaining_effort: float | None = None
    skill_tags: list[str] = Field(default_factory=list)
    use_llm: bool = True


class DraftConfirmRequest(ApiModel):
    expected_version: int = Field(ge=1)
    owner_overrides: dict[int, uuid.UUID] = Field(default_factory=dict)
    estimate_overrides: dict[int, float] = Field(default_factory=dict)
    priority_override: Priority | None = None
    removed_seqs: list[int] = Field(default_factory=list)
    idempotency_key: str = Field(min_length=1, max_length=200)


class SubtaskPatch(ApiModel):
    seq: int
    title: str | None = None
    acceptance_criteria: str | None = None
    estimate_days: float | None = None
    owner_user_id: uuid.UUID | None = None
    priority: Priority | None = None


class DraftPatch(ApiModel):
    subtasks: list[SubtaskPatch] = Field(default_factory=list)
    removed_seqs: list[int] = Field(default_factory=list)
    priority_override: Priority | None = None
    planned_finish: date | None = None
    expected_version: int = Field(ge=1)
    # 只用于给出确定错误码（40012），不参与更新：docs/21 §21.2.2 规定两者不可改。
    raw_text: str | None = None
    project_id: uuid.UUID | None = None


class TaskListQuery(PageQuery):
    project_id: uuid.UUID | None = None
    status: list[str] = Field(default_factory=list)
    priority: list[Priority] = Field(default_factory=list)
    owner_user_id: uuid.UUID | None = None
    q: str | None = None


# ---- 响应 ----


class PriorityBreakdown(BaseModel):
    business_impact_raw: float
    urgency_raw: float
    dependency_raw: float
    risk_raw: float
    weights: dict[str, float] = Field(default_factory=dict)
    weighted: dict[str, float] = Field(default_factory=dict)
    score: float
    priority: Priority
    reasons: list[str] = Field(default_factory=list)
    algorithm_version: str = "priority-score/v1"


class DurationEstimate(BaseModel):
    remaining_effort: float
    productivity: float
    predicted_remaining_days: float
    predicted_finish: date
    planned_finish: date | None = None
    delay_days: float
    source: DurationSource
    degraded: bool = False
    algorithm_version: str = "duration/v1"
    # 文档未列字段：`duration_insufficient` / `productivity_fallback` 这类提示需要落点。
    notes: list[str] = Field(default_factory=list)


class OwnerSuggestion(BaseModel):
    user_id: uuid.UUID
    display_name: str
    score: float
    skill_hit: bool
    open_tasks: int
    recent_similar: int
    low_confidence: bool = False
    reasons: list[str] = Field(default_factory=list)


class SubtaskDraft(BaseModel):
    seq: int
    display_key: str
    title: str
    acceptance_criteria: str
    owner_user_id: uuid.UUID | None = None
    estimate_days: float
    priority: Priority
    status: SubtaskStatus = SubtaskStatus.PROPOSED


class DependencyEdge(BaseModel):
    from_seq: int
    to_task_id: str | None = None
    type: DependencyType
    confidence: float
    matched_terms: list[str] = Field(default_factory=list)


class TaskDraft(ApiModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    raw_text: str
    status: DraftStatus
    subtasks: list[SubtaskDraft] = Field(default_factory=list)
    priority: PriorityBreakdown
    duration: DurationEstimate | None = None
    dependencies: list[DependencyEdge] = Field(default_factory=list)
    owner_suggestions: list[OwnerSuggestion] = Field(default_factory=list)
    context_refs: list[SourceRef] = Field(default_factory=list)
    edited_fields: list[str] = Field(default_factory=list)
    degraded: bool = False
    version: int = 1
    expires_at: datetime
    trace: Trace


class TaskDTO(ApiModel):
    """Plane 原生任务（docs/21 §21.2.2）：`status` 不做枚举映射，`id` 是 Plane 外部 id。"""

    id: str
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    title: str
    description: str | None = None
    status: str
    priority: Priority | None = None
    owner_user_id: uuid.UUID | None = None
    estimate_days: float | None = None
    planned_finish: date | None = None
    draft_id: uuid.UUID | None = None
    trace: Trace


class TaskConfirmResult(ApiModel):
    draft_id: uuid.UUID
    status: DraftStatus
    sync_state: SyncState
    tasks: list[TaskDTO] = Field(default_factory=list)
    mapping: list[SourceRef] = Field(default_factory=list)
    trace: Trace


TaskDraftDTO = TaskDraft
"""文档名 `TaskDraft` 同时是 ORM 模型名，别名供服务层显式区分。"""


class SubtaskDraftListSchema(BaseModel):
    """`llm.complete(json_schema=...)` 用的 JSON Schema 载体（docs/21 §21.4.8）。"""

    model_config = ConfigDict(extra="ignore")

    subtasks: list[SubtaskDraft] = Field(default_factory=list)


__all__ = [
    "DependencyEdge",
    "DependencyType",
    "DraftConfirmRequest",
    "DraftPatch",
    "DraftStatus",
    "DurationEstimate",
    "DurationSource",
    "OwnerSuggestion",
    "Priority",
    "PriorityBreakdown",
    "SubtaskDraft",
    "SubtaskDraftListSchema",
    "SubtaskPatch",
    "SubtaskStatus",
    "SyncState",
    "TaskConfirmResult",
    "TaskDTO",
    "TaskDraft",
    "TaskDraftDTO",
    "TaskDraftRequest",
    "TaskListQuery",
]

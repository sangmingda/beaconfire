"""Agent 运行域模型：agent_runs / agent_tool_calls / task_drafts（docs/19 §19.2.2）。"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, uuid_pk
from .core import JSONType


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running','succeeded','failed','degraded')", name="status_enum"
        ),
        # docs/19 写作 created_at DESC；B-tree 可反向扫描，等价的升序声明不改变查询效果。
        Index("ix_agent_runs_scope", "workspace_id", "created_at"),
        {"schema": "agent"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    model: Mapped[str | None] = mapped_column(String(64))
    input: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    degraded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentToolCall(Base):
    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        CheckConstraint("status IN ('ok','error')", name="status_enum"),
        Index("ix_agent_tool_calls_run_id", "run_id"),
        {"schema": "agent"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent.agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

class TaskDraft(Base, TimestampMixin):
    """自然语言→任务草案（docs/21 §21.2；09 §9.3 清单外的新增表，已在 19 篇登记）。"""

    __tablename__ = "task_drafts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('generated','edited','confirmed','synced','sync_failed','expired')",
            name="status_enum",
        ),
        Index("ix_task_drafts_scope", "workspace_id", "project_id", "created_at"),
        Index("ix_task_drafts_ttl", "status", "expires_at"),
        {"schema": "agent"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("core.projects.id", ondelete="SET NULL")
    )
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="generated")
    subtasks: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    breakdown: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    duration: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    dependencies: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    owner_suggestions: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    edited_fields: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    degraded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # 乐观锁：PATCH/CONFIRM 必须带 expected_version（docs/21 §21.6）。
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent.agent_runs.id", ondelete="SET NULL")
    )
    # `TaskDraft` DTO 的 `context_refs`/`trace` 在 §21.2.3 的列清单里没有落点，但 DTO 必须回显，
    # 故一并落列：`trace.data_quality.notes` 是 §21.4 各种降级说明的唯一收口处，
    # 重新计算会丢上下文（例如记忆命中的 `computed_at`），所以按生成时快照持久化。
    context_refs: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    trace: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    # 以下 4 列入参在 `TaskDraftRequest`/`DraftPatch` 里存在，DTO 不回显（docs/21 §21.2.2）。
    # 单独落列而不仅存在 `duration.planned_finish`：`duration=None`（缺估时）时仍要保留用户输入。
    planned_finish: Mapped[date | None] = mapped_column(Date)
    remaining_effort: Mapped[float | None] = mapped_column(Float)
    skill_tags: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    use_llm: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    # 确认幂等：docs/21 §21.2.3 指向 `integration.idempotency_keys`，该表不在 09 §9.3 的
    # 18 张表清单内且本阶段禁止加表，故把 `scope=confirm:{draft_id}` 的一对一记录落在草案行上。
    confirm_key: Mapped[str | None] = mapped_column(String(200))
    confirm_request_hash: Mapped[str | None] = mapped_column(String(64))
    confirm_response: Mapped[dict[str, Any] | None] = mapped_column(JSONType)

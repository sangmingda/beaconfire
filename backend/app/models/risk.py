"""风险域模型：risk_snapshots / alerts（docs/19 §19.2.2）。"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, uuid_pk
from .core import JSONType


class RiskSnapshot(Base):
    __tablename__ = "risk_snapshots"
    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        CheckConstraint("level IN ('low','medium','high','critical')", name="level_enum"),
        # docs/19 写作 computed_at DESC；B-tree 可反向扫描，等价的升序声明不改变查询效果。
        Index("ix_snapshots_scope", "workspace_id", "project_id", "computed_at"),
        {"schema": "risk"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.projects.id", ondelete="SET NULL"))
    task_external_id: Mapped[str | None] = mapped_column(String(64))
    risk_type: Mapped[str] = mapped_column(String(24), nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), nullable=False)
    factors: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    sources: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Alert(Base, TimestampMixin):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("workspace_id", "dedup_key", name="uq_alerts_workspace_dedup_key"),
        CheckConstraint(
            "status IN ('open','acknowledged','resolved','dismissed')", name="status_enum"
        ),
        Index("ix_alerts_scope", "workspace_id", "status", "created_at"),
        {"schema": "risk"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    risk_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("risk.risk_snapshots.id", ondelete="SET NULL")
    )
    dedup_key: Mapped[str] = mapped_column(String(160), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

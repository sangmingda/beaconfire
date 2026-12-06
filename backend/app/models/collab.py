"""协作域模型：meetings / action_items / decisions（docs/19 §19.2.2）。"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, uuid_pk
from .core import JSONType


class Meeting(Base, TimestampMixin):
    __tablename__ = "meetings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','transcribing','structured','confirmed')", name="status_enum"
        ),
        # docs/19 写作 held_at DESC；B-tree 可反向扫描，等价的升序声明不改变查询效果。
        Index("ix_meetings_scope", "workspace_id", "held_at"),
        {"schema": "collab"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.projects.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    held_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    transcript: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    participants: Mapped[list[Any]] = mapped_column(JSONType, nullable=False, default=list)


class ActionItem(Base, TimestampMixin):
    __tablename__ = "action_items"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open','in_progress','done','cancelled')", name="status_enum"
        ),
        Index("ix_action_items_scope", "workspace_id", "status", "due_date"),
        {"schema": "collab"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("collab.meetings.id", ondelete="SET NULL")
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.users.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")


class Decision(Base, TimestampMixin):
    __tablename__ = "decisions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('proposed','confirmed','superseded')", name="status_enum"
        ),
        # docs/19 写作 decided_at DESC；B-tree 可反向扫描，等价的升序声明不改变查询效果。
        Index("ix_decisions_scope", "workspace_id", "decided_at"),
        {"schema": "collab"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    meeting_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("collab.meetings.id", ondelete="SET NULL")
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column()
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="proposed")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

"""审计域模型：audit_logs（docs/19 §19.2.2）。"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, uuid_pk
from .core import JSONType


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            "action IN ('create','update','delete','role_change','status_change','confirm','sync')",
            name="action_enum",
        ),
        # docs/19 写作 created_at DESC；B-tree 可反向扫描，等价的升序声明不改变查询效果。
        Index("ix_audit_scope", "workspace_id", "created_at"),
        Index("ix_audit_target", "target_type", "target_id"),
        {"schema": "audit"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    # 刻意不设外键：避免级联删除破坏审计（docs/09 §9.5、docs/19 §19.2.2）。
    workspace_id: Mapped[uuid.UUID | None] = mapped_column()
    actor_id: Mapped[uuid.UUID | None] = mapped_column()
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[uuid.UUID | None] = mapped_column()
    request_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

"""记忆域模型：memory_items / memory_sources / memory_relations（docs/19 §19.2.2）。"""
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


class MemoryItem(Base, TimestampMixin):
    __tablename__ = "memory_items"
    __table_args__ = (
        # memory_type 白名单由 M07 维护，本篇不固化（docs/19 §19.2.2）。
        CheckConstraint("importance BETWEEN 0 AND 1", name="importance_range"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        CheckConstraint("status IN ('active','invalidated','merged')", name="status_enum"),
        CheckConstraint(
            "review_status IN ('pending','approved','rejected')", name="review_status_enum"
        ),
        # PostgreSQL 侧另有部分唯一：UNIQUE (workspace_id, content_hash) WHERE status <> 'invalidated'；
        # SQLite 无部分索引等价物，去重由 M07 服务层在写入前用 content_hash 查询补足（docs/24 §24.4.2）。
        Index("ix_memory_items_content_hash", "workspace_id", "content_hash"),
        # docs/19 写作 created_at DESC；B-tree 可反向扫描，等价的升序声明不改变查询效果。
        Index("ix_memory_items_scope", "workspace_id", "memory_type", "created_at"),
        {"schema": "memory"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.projects.id", ondelete="SET NULL"))
    memory_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # sha256(normalized_text)，去重与审计的落点（docs/24 §24.4.2）。
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    importance: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.5"))
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.5"))
    # metadata 是 Declarative 保留属性名，属性改用 metadata_，列名仍是 metadata。
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONType, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    # 被本条取代的旧记忆；自引用外键，删除旧条时置空。
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("memory.memory_items.id", ondelete="SET NULL")
    )
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_reason: Mapped[str | None] = mapped_column(Text)



class MemorySource(Base):
    __tablename__ = "memory_sources"
    __table_args__ = (
        UniqueConstraint(
            "memory_item_id", "source_type", "source_id", name="uq_memory_sources_item_type_source"
        ),
        Index("ix_memory_sources_source_type_source_id", "source_type", "source_id"),
        {"schema": "memory"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    memory_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column()
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MemoryRelation(Base):
    __tablename__ = "memory_relations"
    __table_args__ = (
        UniqueConstraint(
            "from_memory_id", "to_memory_id", "relation_type", name="uq_memory_relations_from_to_type"
        ),
        CheckConstraint("from_memory_id <> to_memory_id", name="no_self_relation"),
        Index("ix_memory_relations_to_memory_id", "to_memory_id"),
        {"schema": "memory"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    from_memory_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"), nullable=False
    )
    to_memory_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"), nullable=False
    )
    relation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.5"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

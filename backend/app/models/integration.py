"""集成域模型：connectors / webhook_events / external_objects（docs/19 §19.2.2）。

列命名口径：`docs/24` §24.4 把原始外部载荷记作 `raw_payload`，这里统一用它，
避免同一概念在文档与库表之间出现两个名字。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, uuid_pk
from .core import JSONType


class Connector(Base, TimestampMixin):
    __tablename__ = "connectors"
    __table_args__ = (
        UniqueConstraint("workspace_id", "provider", name="uq_connectors_workspace_provider"),
        CheckConstraint("provider IN ('plane')", name="provider_enum"),
        Index("ix_connectors_workspace_id", "workspace_id"),
        {"schema": "integration"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    base_url: Mapped[str | None] = mapped_column(Text)
    # 密钥不落库，只存 credential_ref 指向密钥存储。
    credential_ref: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    __table_args__ = (
        # 幂等落点：dedup_key = sha256(delivery_id|event_type|object_id)（docs/24 §24.4.7）。
        UniqueConstraint("dedup_key", name="uq_webhook_events_dedup_key"),
        CheckConstraint(
            "status IN ('received','processed','duplicate','failed')", name="status_enum"
        ),
        Index("ix_webhook_events_retry", "status", "next_retry_at"),
        Index("ix_webhook_events_object", "object_type", "object_external_id"),
        Index("ix_webhook_events_scope", "workspace_id", "created_at"),
        {"schema": "integration"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    # 事件可能先于 Workspace 关联到达，故可空；命中后由服务层补写。
    # 与 DDL 一致：ON DELETE SET NULL（删除 Workspace 不连带删除审计性事件）。
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="SET NULL")
    )
    connector_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("integration.connectors.id", ondelete="SET NULL")
    )
    dedup_key: Mapped[str] = mapped_column(String(64), nullable=False)
    delivery_id: Mapped[str | None] = mapped_column(String(128))
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="plane")
    external_event_id: Mapped[str | None] = mapped_column(String(128))
    event_type: Mapped[str | None] = mapped_column(String(64))
    object_type: Mapped[str | None] = mapped_column(String(32))
    object_external_id: Mapped[str | None] = mapped_column(String(128))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    raw_body_sha256: Mapped[str | None] = mapped_column(String(64))
    signature_valid: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="received")
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    dead_letter: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExternalObject(Base, TimestampMixin):
    __tablename__ = "external_objects"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "object_type",
            "internal_id",
            name="uq_external_objects_workspace_type_internal",
        ),
        UniqueConstraint(
            "workspace_id",
            "object_type",
            "external_id",
            name="uq_external_objects_workspace_type_external",
        ),
        UniqueConstraint(
            "workspace_id",
            "object_type",
            "external_key",
            name="uq_external_objects_workspace_type_key",
        ),
        CheckConstraint(
            "object_type IN ('plane_project','plane_task','plane_issue')", name="object_type_enum"
        ),
        CheckConstraint("sync_status IN ('pending','synced','failed')", name="sync_status_enum"),
        Index("ix_external_objects_scan", "workspace_id", "sync_status"),
        {"schema": "integration"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    connector_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("integration.connectors.id", ondelete="SET NULL")
    )
    object_type: Mapped[str] = mapped_column(String(32), nullable=False)
    internal_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    external_key: Mapped[str | None] = mapped_column(String(200))
    # 允许跨对象种类引用（docs/24 §24.4.10：不设外键）。
    platform_id: Mapped[uuid.UUID | None] = mapped_column()
    sync_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 外部对象快照：LocalPlaneAdapter 把 Plane 任务字段写在这里，使平台在
    # 无真实 Plane 实例时仍能读出一致的任务列表（docs/19 表清单之外的补充列，
    # 已在 database/README.md 登记）。
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)

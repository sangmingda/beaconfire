"""集成域 Repository（docs/24 §24.7、§24.8）。"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select

from ..core.clock import get_clock
from ..models.integration import Connector, ExternalObject, WebhookEvent
from .base import BaseRepository


class ConnectorRepository(BaseRepository[Connector]):
    model = Connector

    async def by_provider(self, provider: str = "plane") -> Connector | None:
        stmt = self._scoped().where(Connector.provider == provider)
        return (await self.session.execute(stmt)).scalar_one_or_none()


class ExternalObjectRepository(BaseRepository[ExternalObject]):
    model = ExternalObject

    async def by_external_key(self, external_key: str) -> ExternalObject | None:
        stmt = self._scoped().where(ExternalObject.external_key == external_key)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def by_external_id(self, object_type: str, external_id: str) -> ExternalObject | None:
        stmt = self._scoped().where(
            ExternalObject.object_type == object_type,
            ExternalObject.external_id == external_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_by_type(self, object_type: str, *, sync_status: str | None = None) -> list[ExternalObject]:
        stmt = self._scoped().where(ExternalObject.object_type == object_type)
        if sync_status is not None:
            stmt = stmt.where(ExternalObject.sync_status == sync_status)
        return await self.list_all(stmt.order_by(ExternalObject.created_at))

    async def put(
        self,
        *,
        connector_id: uuid.UUID | None,
        object_type: str,
        external_id: str,
        external_key: str | None,
        internal_id: uuid.UUID | None = None,
        raw_payload: dict[str, Any] | None = None,
        sync_status: str = "synced",
    ) -> ExternalObject:
        """按 external_key / external_id 幂等写入映射。"""
        existing = None
        if external_key:
            existing = await self.by_external_key(external_key)
        if existing is None:
            existing = await self.by_external_id(object_type, external_id)
        if existing is not None:
            if raw_payload is not None:
                existing.raw_payload = raw_payload
            existing.sync_status = sync_status
            existing.last_synced_at = get_clock().now()
            return await self.save(existing)
        obj = ExternalObject(
            connector_id=connector_id,
            object_type=object_type,
            internal_id=internal_id or uuid.uuid4(),
            external_id=external_id,
            external_key=external_key,
            sync_status=sync_status,
            last_synced_at=None,
            raw_payload=raw_payload or {},
        )
        return await self.insert(obj)


class WebhookEventRepository(BaseRepository[WebhookEvent]):
    model = WebhookEvent

    def _scoped(self):  # type: ignore[override]
        stmt = select(WebhookEvent).where(WebhookEvent.workspace_id == self.workspace_id)
        return stmt

    async def by_dedup_key(self, dedup_key: str) -> WebhookEvent | None:
        stmt = self._scoped().where(WebhookEvent.dedup_key == dedup_key)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_retryable(self, limit: int = 50) -> list[WebhookEvent]:
        """待重试事件（docs/24 §24.6）：未进死信、未处理完、退避时间已到。

        重试策略由服务层按 `5s → 30s → 2min → 10min → 30min` 计算 `next_retry_at`，
        仓库层只负责筛选，不自行改状态。
        """
        now = get_clock().now()
        stmt = (
            self._scoped()
            .where(
                WebhookEvent.dead_letter.is_(False),
                WebhookEvent.processed_at.is_(None),
                or_(
                    WebhookEvent.next_retry_at.is_(None),
                    WebhookEvent.next_retry_at <= now,
                ),
            )
            .order_by(WebhookEvent.created_at.asc())
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars())

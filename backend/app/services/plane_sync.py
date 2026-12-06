"""Plane 同步与 Webhook 消费服务（docs/24 §24.4.7—§24.4.10）。

`sync` 对账 Plane 快照；`handle_webhook` / `retry_pending` 受理投递并按退避曲线重试。
只依赖 Protocol / Repository，不接触 `AsyncSession`。
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from ..adapters.protocols import PlaneConnector, PlaneProject, PlaneTask
from ..core.clock import Clock
from ..core.config import Settings
from ..core.errors import AppError, dependency_unavailable
from ..models.integration import Connector, WebhookEvent
from ..repositories.integration import (
    ConnectorRepository,
    ExternalObjectRepository,
    WebhookEventRepository,
)
from ..schemas.plane import (ConnectorDTO, PlaneSyncRequest, RetryResult, SyncReport,
                             WebhookAck, WebhookEventRequest)

# 失败退避曲线（docs/24 §24.4.10）：5s → 30s → 2min → 10min → 30min。
BACKOFF_SECONDS: tuple[int, ...] = (5, 30, 120, 600, 1800)
_ALIASES = {"project": "plane_project", "task": "plane_task", "issue": "plane_issue"}
_FIELDS = ("id", "workspace_id", "provider", "base_url", "status", "credential_ref",
           "config", "created_at", "updated_at")


def normalize_object_type(value: str) -> str:
    """把 `project/task/issue` 归一化成库内取值 `plane_*`。"""
    key = (value or "").strip().lower()
    return _ALIASES.get(key, key)


def object_external_key(object_type: str, external_id: str) -> str:
    """幂等键 `plane:<type>:<id>`，同步与 Webhook 共用同一口径。"""
    return f"plane:{normalize_object_type(object_type).removeprefix('plane_')}:{external_id}"


def dedup_key_for(event_id: str) -> str:
    """Webhook 幂等键：同一 `event_id` 视为同一次投递（docs/24 §24.4.8）。"""
    return hashlib.sha256(f"plane|{event_id}".encode("utf-8")).hexdigest()


def backoff_seconds(attempts: int) -> int:
    """第 n 次失败后的退避秒数（超长钉在最后一档）。"""
    return BACKOFF_SECONDS[min(max(attempts, 1), len(BACKOFF_SECONDS)) - 1]


def event_type_for(object_type: str, action: str) -> str:
    """`plane_task` + `created` → `task.created`（docs/24 §24.4.9）。"""
    return f"{normalize_object_type(object_type).removeprefix('plane_')}.{action.strip().lower()}"


def _object_id(payload: dict[str, Any] | None) -> str | None:
    """从载荷里挖出对象 ID，兼容 `id` / `object_id` / 嵌套对象。"""
    if not isinstance(payload, dict):
        return None
    for key in ("object_id", "external_id", "id"):
        value = payload.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
            return str(value).strip()
    for key in ("task", "project", "issue"):
        nested = payload.get(key)
        if isinstance(nested, dict) and _object_id(nested):
            return _object_id(nested)
    return None


@dataclass(slots=True)
class PlaneSyncService:
    """Plane 集成服务：带 connector_id 的幂等写入 + Webhook 消费。"""

    objects: ExternalObjectRepository
    events: WebhookEventRepository
    connectors: ConnectorRepository
    plane: PlaneConnector
    clock: Clock
    settings: Settings

    async def list_connectors(self) -> list[ConnectorDTO]:
        """当前 Workspace 的连接器列表（不预置任何连接器）。"""
        rows = await self.connectors.list_all()
        return [ConnectorDTO(**{n: getattr(r, n) for n in _FIELDS}) for r in rows]

    async def sync(self, req: PlaneSyncRequest) -> SyncReport:
        """拉取并 upsert；适配器异常一律转 `10008`，绝不静默吞掉。"""
        connector_id = await self._connector_id()
        report = SyncReport(project_external_id=req.project_external_id, synced_at=self.clock.now())
        try:
            projects = await self.plane.list_projects(workspace_id=self.objects.workspace_id)
            if req.project_external_id:
                projects = [p for p in projects if p.external_id == req.project_external_id]
            for project in projects:
                report.projects_synced += 1
                created = await self._upsert_project(connector_id, project)
                report.created += int(created)
                report.updated += int(not created)
                tasks = await self.plane.list_tasks(
                    workspace_id=self.objects.workspace_id,
                    project_external_id=project.external_id,
                )
                for task in tasks:
                    report.tasks_synced += 1
                    fresh = await self._upsert_task(connector_id, task, project.external_id)
                    report.created += int(fresh)
                    report.updated += int(not fresh)
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - 依赖故障统一转成 10008
            raise dependency_unavailable("plane", f"Plane 同步失败：{exc}") from exc
        return report

    async def _connector_id(self) -> uuid.UUID:
        """同步前确保存在 Plane 连接器（幂等，与 LocalPlaneAdapter 同口径）。"""
        connector = await self.connectors.by_provider("plane")
        if connector is None:
            connector = await self.connectors.insert(
                Connector(provider="plane", base_url="local://plane", status="active",
                          config={"mode": "local"}),
            )
        return connector.id

    async def _upsert(self, connector_id: uuid.UUID | None, object_type: str, external_id: str,
                      external_key: str, payload: dict[str, Any]) -> bool:
        """upsert 一行快照，返回是否新建。"""
        row = await self.objects.by_external_key(external_key)
        if row is None:
            row = await self.objects.by_external_id(object_type, external_id)
        await self.objects.put(
            connector_id=connector_id,
            object_type=object_type,
            external_id=external_id,
            external_key=external_key,
            raw_payload=payload,
            sync_status="synced",
        )
        return row is None

    async def _upsert_project(self, connector_id: uuid.UUID | None, project: PlaneProject) -> bool:
        payload = dict(project.raw or {})
        payload.update({"name": project.name, "identifier": project.identifier})
        if project.status:
            payload["status"] = project.status
        return await self._upsert(
            connector_id, "plane_project", project.external_id,
            object_external_key("plane_project", project.external_id), payload,
        )

    async def _upsert_task(self, connector_id: uuid.UUID | None, task: PlaneTask,
                           project_external_id: str) -> bool:
        payload = dict(task.raw or {})
        payload.update({
            "title": task.title,
            "status": task.status or "todo",
            "project_external_id": task.project_external_id or project_external_id,
        })
        for name in ("assignee", "due_date", "estimate_days"):
            if getattr(task, name) is not None:
                payload[name] = getattr(task, name)
        return await self._upsert(
            connector_id, "plane_task", task.external_id,
            task.external_key or object_external_key("plane_task", task.external_id), payload,
        )

    async def handle_webhook(self, req: WebhookEventRequest) -> WebhookAck:
        """受理一次投递；同一 `event_id` 重复投递只记状态，不重复产生副作用。"""
        key = dedup_key_for(req.event_id)
        event = await self.events.by_dedup_key(key)
        if event is not None:
            event.status = "duplicate"
            event.processed_at = self.clock.now()
            await self.events.save(event)
            return self._ack(event, key, duplicate=True)
        event = await self.events.insert(WebhookEvent(
            workspace_id=self.events.workspace_id,
            dedup_key=key,
            provider="plane",
            external_event_id=req.event_id,
            event_type=event_type_for(req.object_type, req.action),
            object_type=normalize_object_type(req.object_type),
            object_external_id=_object_id(req.payload),
            raw_payload=dict(req.payload or {}),
            signature_valid=False,
            status="received",
        ))
        await self._consume(event, platform_id=req.platform_id)
        return self._ack(event, key, duplicate=False)

    async def retry_pending(self, limit: int = 50) -> RetryResult:
        """重新消费到期的失败事件（docs/24 §24.6）。"""
        result = RetryResult()
        for event in await self.events.list_retryable(limit):
            result.retried += 1
            result.event_ids.append(str(event.id))
            await self._consume(event)
            if event.status == "processed":
                result.succeeded += 1
            else:
                result.failed += 1
                result.dead_lettered += int(bool(event.dead_letter))
        return result

    async def _consume(self, event: WebhookEvent, *, platform_id: uuid.UUID | None = None) -> None:
        """消费事件：落 `external_objects`；失败按退避曲线排下一次重试。"""
        try:
            object_type = normalize_object_type(event.object_type)
            external_id = event.object_external_id or _object_id(event.raw_payload)
            if not external_id:
                raise ValueError("Webhook 载荷缺少对象 ID（id/object_id/external_id）")
            obj = await self.objects.put(
                connector_id=event.connector_id,
                object_type=object_type,
                external_id=external_id,
                external_key=object_external_key(object_type, external_id),
                internal_id=platform_id,
                raw_payload=dict(event.raw_payload or {}),
                sync_status="synced",
            )
            if platform_id is not None and obj.platform_id != platform_id:
                obj.platform_id = platform_id
                await self.objects.save(obj)
        except Exception as exc:  # noqa: BLE001 - 失败要落库，回执仍返回 code 0
            await self._fail(event, f"{type(exc).__name__}: {exc}")
            return
        event.status = "processed"
        event.processed_at = self.clock.now()
        event.next_retry_at = None
        event.last_error = None
        await self.events.save(event)

    async def _fail(self, event: WebhookEvent, error: str) -> None:
        event.attempts = int(event.attempts or 0) + 1
        event.status = "failed"
        event.last_error = error[:1000]
        event.processed_at = None
        if event.attempts >= int(self.settings.webhook_max_attempts):
            event.dead_letter = True
            event.next_retry_at = None
        else:
            event.next_retry_at = self.clock.now() + timedelta(seconds=backoff_seconds(event.attempts))
        await self.events.save(event)

    @staticmethod
    def _ack(event: WebhookEvent, dedup_key: str, *, duplicate: bool) -> WebhookAck:
        return WebhookAck(
            dedup_key=dedup_key,
            event_id=event.external_event_id or "",
            status="duplicate" if duplicate else event.status,
            duplicate=duplicate,
            attempts=int(event.attempts or 0),
            next_retry_at=event.next_retry_at,
            last_error=event.last_error,
        )

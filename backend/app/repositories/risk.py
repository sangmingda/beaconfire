"""风险域仓储：风险快照与预警（docs/19 §19.3、§19.4）。

所有查询都经 `BaseRepository._scoped()`，天然带 Workspace 隔离；
写入口只暴露 `insert/save`，`workspace_id` 一律由仓储覆写，忽略调用方取值。
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Select

from ..models.risk import Alert, RiskSnapshot
from .base import BaseRepository


class RiskSnapshotRepository(BaseRepository[RiskSnapshot]):
    """`risk.risk_snapshots` 仓储。"""

    model = RiskSnapshot

    def query(
        self,
        *,
        project_id: uuid.UUID | None = None,
        level: str | None = None,
        risk_type: str | None = None,
        task_external_id: str | None = None,
    ) -> Select[Any]:
        """按项目/等级/类型组合筛选，按计算时间倒序（最新快照在前）。"""
        stmt = self._scoped()
        if project_id is not None:
            stmt = stmt.where(RiskSnapshot.project_id == project_id)
        if level is not None:
            stmt = stmt.where(RiskSnapshot.level == level)
        if risk_type is not None:
            stmt = stmt.where(RiskSnapshot.risk_type == risk_type)
        if task_external_id is not None:
            stmt = stmt.where(RiskSnapshot.task_external_id == task_external_id)
        return stmt.order_by(RiskSnapshot.computed_at.desc(), RiskSnapshot.id)

    async def list_by_task(
        self, task_external_id: str, *, risk_type: str | None = None
    ) -> list[RiskSnapshot]:
        """取某任务的历史快照（同一对象多次重算会多条）。"""
        stmt = self.query(task_external_id=task_external_id, risk_type=risk_type)
        return await self.list_all(stmt)

    async def latest(
        self, *, project_id: uuid.UUID | None = None, risk_type: str | None = None
    ) -> RiskSnapshot | None:
        """取最新一条快照，无数据时返回 None。"""
        stmt = self.query(project_id=project_id, risk_type=risk_type).limit(1)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def exists_for_day(
        self, *, task_external_id: str, risk_type: str, computed_at_gte: Any
    ) -> bool:
        """同一天是否已写过该任务该类型的快照（幂等判断用）。"""
        stmt = (
            self._scoped()
            .where(
                RiskSnapshot.task_external_id == task_external_id,
                RiskSnapshot.risk_type == risk_type,
                RiskSnapshot.computed_at >= computed_at_gte,
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None


class AlertRepository(BaseRepository[Alert]):
    """`risk.alerts` 仓储。"""

    model = Alert

    def query(
        self,
        *,
        status: str | None = None,
        level: str | None = None,
        project_id: uuid.UUID | None = None,
        risk_type: str | None = None,
    ) -> Select[Any]:
        """按状态/等级/项目筛选，最新的预警排前面。"""
        stmt = self._scoped()
        if status is not None:
            stmt = stmt.where(Alert.status == status)
        if level is not None:
            stmt = stmt.where(Alert.level == level)
        if project_id is not None:
            stmt = stmt.where(Alert.project_id == project_id)
        if risk_type is not None:
            stmt = stmt.where(Alert.dedup_key.like(f"%:{risk_type}:%"))
        return stmt.order_by(Alert.created_at.desc(), Alert.id)

    async def by_dedup_key(self, dedup_key: str) -> Alert | None:
        """按去重键查唯一预警（`uq_alerts_workspace_dedup_key`）。"""
        stmt = self._scoped().where(Alert.dedup_key == dedup_key)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_open(self, *, project_id: uuid.UUID | None = None) -> list[Alert]:
        """未关闭的预警：open + acknowledged。"""
        stmt = self.query(project_id=project_id).where(Alert.status != "resolved")
        return await self.list_all(stmt)

    async def list_by_level(self, level: str, *, project_id: uuid.UUID | None = None) -> list[Alert]:
        """按等级取预警（不区分状态），供「只看高危」场景使用。"""
        return await self.list_all(self.query(level=level, project_id=project_id))

    async def upsert_by_dedup_key(
        self, snapshot: RiskSnapshot, *, dedup_key: str, title: str, detail: str
    ) -> bool:
        """按去重键写预警：已存在则刷新内容（resolved 的重新打开），返回是否新建。"""
        existing = await self.by_dedup_key(dedup_key)
        if existing is None:
            await self.insert(
                Alert(
                    project_id=snapshot.project_id,
                    risk_snapshot_id=snapshot.id,
                    dedup_key=dedup_key,
                    level=snapshot.level,
                    title=title[:200],
                    detail=detail,
                    status="open",
                )
            )
            return True
        existing.level = snapshot.level
        existing.risk_snapshot_id = snapshot.id
        existing.title = title[:200]
        existing.detail = detail
        if existing.status == "resolved":
            existing.status = "open"
            existing.resolved_at = None
        await self.save(existing)
        return False

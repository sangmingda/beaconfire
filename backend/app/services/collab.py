"""协作域服务：会议纪要结构化编排与待办/决策维护（docs/23 §23.3—§23.5）。

抽取链（LLM 优先 + 规则兜底 + 降级标记）在 `collab_extract`，本模块只做编排与落库；
原文为空或抽不出任何条目时不写库：会议保持 `draft`，回 `data_quality=insufficient`
并说明原因，绝不编造待办与决策。时间统一取注入的 Clock。
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..adapters.protocols import LLMProvider
from ..core.clock import Clock
from ..core.errors import AppError, invalid_state, meeting_not_found, minutes_missing, validation
from ..models.collab import ActionItem, Decision, Meeting
from ..repositories.collab import ActionItemRepository, DecisionRepository, MeetingRepository
from ..repositories.core import WorkspaceMemberRepository
from ..schemas.collab import (
    ACTION_ITEM_STATUSES, DECISION_STATUSES, ActionItemPatch, ConfirmResult,
    DecisionCreateRequest, DecisionPatch, MeetingCreateRequest, StructureResult,
    action_item_dto, decision_dto, meeting_detail_dto, meeting_dto,
)
from ..schemas.common import paginate
from .collab_extract import EMPTY_REASON, extract_minutes


class CollabService:
    """会议纪要协同用例编排；数据库访问全部走 repository。"""

    def __init__(
        self, session: AsyncSession, workspace_id: uuid.UUID, clock: Clock, llm: LLMProvider
    ) -> None:
        self.clock = clock
        self.llm = llm
        self.meetings = MeetingRepository(session, workspace_id)
        self.actions = ActionItemRepository(session, workspace_id)
        self.decisions = DecisionRepository(session, workspace_id)
        self.members = WorkspaceMemberRepository(session, workspace_id)

    async def _require_meeting(self, meeting_id: uuid.UUID) -> Meeting:
        """按 id 取会议，缺失或跨 Workspace 一律 60001（不泄露存在性）。"""
        try:
            return await self.meetings.require(meeting_id)
        except AppError as exc:
            if exc.code == 10004:
                raise meeting_not_found(meeting_id) from exc
            raise

    async def _users(self) -> tuple[dict[str, Any], dict[str, Any], dict[uuid.UUID, str]]:
        """返回 (邮箱→成员, 显示名→成员, 成员 id→显示名)。"""
        users = await self.members.user_map()
        by_email = {u.email.lower(): u for u in users.values() if u.email}
        by_name = {u.display_name: u for u in users.values() if u.display_name}
        return by_email, by_name, {uid: u.display_name for uid, u in users.items()}

    @staticmethod
    def _resolve(hint: str | None, by_email: dict[str, Any],
                 by_name: dict[str, Any]) -> tuple[uuid.UUID | None, str | None]:
        """把责任人线索解析成成员 id；解析不了返回 None，由调用方登记为未解析。"""
        key = (hint or "").strip()
        user = by_email.get(key.lower()) or by_name.get(key) if key else None
        return (user.id if user is not None else None), (key or None)

    @staticmethod
    def _dto(meeting: Meeting, names: dict[uuid.UUID, str], items: list[ActionItem],
             decisions: list[Decision]) -> dict[str, Any]:
        """统一装配会议详情（含待办与决策），供详情与结构化复用。"""
        return meeting_detail_dto(
            meeting,
            action_items=[action_item_dto(item, names.get(item.owner_id)) for item in items],
            decisions=[decision_dto(item) for item in decisions],
        )

    @staticmethod
    def _changes(payload: Any) -> dict[str, Any]:
        """取出显式提交的字段；空 patch 统一报 10001。"""
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise validation("没有需要修改的字段", fields=[])
        return changes

    @staticmethod
    def _insufficient(result: dict[str, Any], reason: str) -> dict[str, Any]:
        """原文不足时不写库，只回质量标记与原因。"""
        result.update(data_quality="insufficient", reason=reason, action_items=[], decisions=[])
        return StructureResult(**result).model_dump(mode="json")

    @staticmethod
    def _check_status(status: str, allowed: tuple[str, ...], label: str) -> None:
        """状态白名单校验，非法值统一报 10001。"""
        if status not in allowed:
            raise validation(f"{label}状态非法", field="status", value=status, allowed=list(allowed))

    async def _add_action(self, meeting: Meeting, raw: dict[str, Any],
                          maps: tuple[dict, dict], unresolved: list[str]) -> ActionItem:
        """落一条 open 待办；责任人解析不到就落 None 并登记到 unresolved。"""
        owner_id, hint = self._resolve(raw.get("owner_hint"), *maps)
        if hint and owner_id is None and hint not in unresolved:
            unresolved.append(hint)
        item = ActionItem(meeting_id=meeting.id, project_id=meeting.project_id,
                          title=raw["title"], owner_id=owner_id,
                          due_date=raw.get("due_date"), status="open")
        await self.actions.insert(item)
        await self.actions.refresh(item)
        return item

    async def create_meeting(self, payload: MeetingCreateRequest) -> dict[str, Any]:
        """登记会议原文，状态固定为 draft（不做任何抽取）。"""
        meeting = Meeting(title=payload.title, held_at=payload.held_at or self.clock.now(),
                          participants=list(payload.participants), project_id=payload.project_id,
                          transcript=payload.transcript, status="draft")
        await self.meetings.insert(meeting)
        await self.meetings.refresh(meeting)
        return meeting_dto(meeting)

    async def structure(self, meeting_id: uuid.UUID) -> dict[str, Any]:
        """抽取纪要：写回 summary、重建待办与决策；已确认会议直接回快照。"""
        meeting = await self._require_meeting(meeting_id)
        by_email, by_name, names = await self._users()
        items = await self.actions.list_by_meeting(meeting.id)
        decisions = await self.decisions.list_by_meeting(meeting.id)
        detail = self._dto(meeting, names, items, decisions)
        result: dict[str, Any] = dict(
            meeting_id=meeting.id, status=meeting.status, summary=meeting.summary,
            degraded=False, data_quality="ok", reason=None, unresolved_owners=[],
            idempotent=meeting.status == "confirmed" and bool(items or decisions),
            action_items=detail["action_items"], decisions=detail["decisions"])
        if result["idempotent"]:
            return StructureResult(**result).model_dump(mode="json")
        transcript = (meeting.transcript or "").strip()
        if not transcript:
            return self._insufficient(result, "会议记录为空，未生成纪要：请补充会议记录后再结构化")
        known = tuple(sorted((name for name in by_name if name), key=lambda n: (-len(n), n)))
        minutes = await extract_minutes(self.llm, transcript, self.clock.now().date(), known)
        if not minutes.actions and not minutes.decisions:
            result.update(degraded=minutes.degraded)
            return self._insufficient(result, minutes.reason or EMPTY_REASON)
        await self.actions.delete_by_meeting(meeting.id)
        await self.decisions.delete_by_meeting(meeting.id)
        meeting.summary = minutes.summary or meeting.summary
        meeting.status = "structured"
        await self.meetings.save(meeting)
        unresolved: list[str] = []
        maps = (by_email, by_name)
        created_actions = [await self._add_action(meeting, raw, maps, unresolved)
                           for raw in minutes.actions]
        created_decisions: list[Decision] = []
        for raw in minutes.decisions:
            decision = Decision(meeting_id=meeting.id, project_id=meeting.project_id,
                                statement=raw["statement"], status="proposed")
            await self.decisions.insert(decision)
            await self.decisions.refresh(decision)
            created_decisions.append(decision)
        await self.meetings.refresh(meeting)
        result.update(status=meeting.status, summary=meeting.summary, degraded=minutes.degraded,
                      reason=minutes.reason, unresolved_owners=unresolved)
        detail = self._dto(meeting, names, created_actions, created_decisions)
        result.update(action_items=detail["action_items"], decisions=detail["decisions"])
        return StructureResult(**result).model_dump(mode="json")

    async def confirm(self, meeting_id: uuid.UUID) -> dict[str, Any]:
        """确认纪要：structured → confirmed；重复确认幂等成功。"""
        meeting = await self._require_meeting(meeting_id)
        if meeting.status not in ("structured", "confirmed"):
            raise minutes_missing(meeting.id)
        items = await self.actions.list_by_meeting(meeting.id)
        decisions = await self.decisions.list_by_meeting(meeting.id)
        idempotent = meeting.status == "confirmed"
        if not idempotent:
            meeting.status = "confirmed"
            await self.meetings.save(meeting)
            await self.meetings.refresh(meeting)
        return ConfirmResult(meeting_id=meeting.id, status=meeting.status, idempotent=idempotent,
                             action_item_count=len(items),
                             decision_count=len(decisions)).model_dump(mode="json")

    async def get_meeting(self, meeting_id: uuid.UUID) -> dict[str, Any]:
        """会议详情：含待办与决策。"""
        meeting = await self._require_meeting(meeting_id)
        _, _, names = await self._users()
        return self._dto(meeting, names, await self.actions.list_by_meeting(meeting.id),
                         await self.decisions.list_by_meeting(meeting.id))

    async def list_meetings(
        self, *, status: str | None = None, project_id: uuid.UUID | None = None,
        page: int = 1, page_size: int = 20,
    ) -> dict[str, Any]:
        """会议分页列表，附带待办/决策条数。"""
        rows, total = await self.meetings.page_filtered(
            status=status, project_id=project_id, page=page, page_size=page_size)
        ids = [row.id for row in rows]
        action_counts = await self.actions.counts_by_meeting(ids)
        decision_counts = await self.decisions.counts_by_meeting(ids)
        items = [meeting_dto(row, action_items=action_counts.get(row.id, 0),
                             decisions=decision_counts.get(row.id, 0))
                 for row in rows]
        return paginate(items, total, page, page_size)

    async def list_actions(
        self, *, owner_id: uuid.UUID | None = None, status: str | None = None,
        project_id: uuid.UUID | None = None, page: int = 1, page_size: int = 20,
    ) -> dict[str, Any]:
        """待办分页列表，支持责任人/状态/项目过滤。"""
        rows, total = await self.actions.page_filtered(
            owner_id=owner_id, status=status, project_id=project_id, page=page, page_size=page_size)
        _, _, names = await self._users()
        items = [action_item_dto(row, names.get(row.owner_id)) for row in rows]
        return paginate(items, total, page, page_size)

    async def update_action(self, action_id: uuid.UUID, payload: ActionItemPatch) -> dict[str, Any]:
        """更新待办；状态走白名单校验，非法值统一报 10001。"""
        item = await self.actions.require(action_id)
        changes = self._changes(payload)
        status = changes.pop("status", None)
        if status is not None and status != item.status:
            self._check_status(status, ACTION_ITEM_STATUSES, "待办")
            item.status = status
        item.title = changes.get("title", item.title)
        item.owner_id = changes.get("owner_id", item.owner_id)
        item.due_date = changes.get("due_date", item.due_date)
        await self.actions.save(item)
        await self.actions.refresh(item)
        _, _, names = await self._users()
        return action_item_dto(item, names.get(item.owner_id))

    async def list_decisions(
        self, *, meeting_id: uuid.UUID | None = None, status: str | None = None,
        project_id: uuid.UUID | None = None, page: int = 1, page_size: int = 20,
    ) -> dict[str, Any]:
        """决策分页列表，支持会议/状态/项目过滤。"""
        rows, total = await self.decisions.page_filtered(
            meeting_id=meeting_id, status=status, project_id=project_id,
            page=page, page_size=page_size)
        return paginate([decision_dto(row) for row in rows], total, page, page_size)

    async def create_decision(self, payload: DecisionCreateRequest) -> dict[str, Any]:
        """登记决策；直接建成 confirmed 时同步写入 decided_at。"""
        status = payload.status or "proposed"
        self._check_status(status, DECISION_STATUSES, "决策")
        if payload.meeting_id is not None:
            await self._require_meeting(payload.meeting_id)
        decision = Decision(meeting_id=payload.meeting_id, project_id=payload.project_id,
                            statement=payload.statement, status=status,
                            decided_at=self.clock.now() if status == "confirmed" else None)
        await self.decisions.insert(decision)
        await self.decisions.refresh(decision)
        return decision_dto(decision)

    async def update_decision(self, decision_id: uuid.UUID, payload: DecisionPatch) -> dict[str, Any]:
        """更新决策；只有已确认的决策才能转 superseded，替代后不可再变更。"""
        decision = await self.decisions.require(decision_id)
        changes = self._changes(payload)
        status = changes.pop("status", None)
        if status is not None and status != decision.status:
            self._check_status(status, DECISION_STATUSES, "决策")
            if decision.status == "superseded":
                raise invalid_state("已被替代的决策不可再变更", status=decision.status)
            if status == "superseded" and decision.status != "confirmed":
                raise invalid_state("只有已确认的决策才能被替代", status=decision.status)
            decision.status = status
            if status == "confirmed" and decision.decided_at is None:
                decision.decided_at = self.clock.now()
        decision.statement = changes.get("statement", decision.statement)
        decision.project_id = changes.get("project_id", decision.project_id)
        await self.decisions.save(decision)
        await self.decisions.refresh(decision)
        return decision_dto(decision)

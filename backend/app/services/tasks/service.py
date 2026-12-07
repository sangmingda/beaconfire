"""任务引擎服务（docs/21 §21.3—§21.9）。

服务层只依赖协议、仓储与 `Clock`：不碰 `Session`，不 import 具体适配器实现。
`sync_failed` 必须落库后才抛 `40008`，所以这里通过仓储显式 commit，
而不是把 `AsyncSession` 交给服务层（见 `BaseRepository.commit` 的说明）。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from ...adapters.protocols import LLMProvider, MemoryAdapter, PlaneConnector, PlaneTask, TaskWriteDTO
from ...core.clock import Clock, TZ
from ...core.errors import (
    INSUFFICIENT_DATA,
    AppError,
    dependency_unavailable,
    draft_already_confirmed,
    draft_expired,
    draft_not_editable,
    draft_or_task_not_found,
    draft_transition_illegal,
    field_permission_denied,
    idempotency_conflict,
    owner_not_in_workspace,
    plane_sync_failed,
    raw_text_invalid,
    subtask_set_invalid,
    task_not_found,
    validation,
)
from ...models.agent import TaskDraft as TaskDraftRow
from ...models.core import Project, User
from ...repositories.agent import AgentRunRepository, TaskDraftRepository
from ...repositories.core import ProjectRepository, UserRepository, WorkspaceMemberRepository
from ...repositories.tasks import IdempotencyRepository, PlaneTaskRepository
from ...schemas.common import DataQuality, SourceRef, Trace
from ...schemas.tasks import (
    DependencyEdge,
    DraftConfirmRequest,
    DraftPatch,
    DraftStatus,
    DurationEstimate,
    Priority,
    PriorityBreakdown,
    SubtaskDraft,
    SubtaskDraftListSchema,
    SyncState,
    TaskConfirmResult,
    TaskDraft,
    TaskDTO,
    TaskDraftRequest,
    TaskListQuery,
)
from .breakdown import (
    detect_dependencies,
    rule_breakdown,
    validate_llm_subtasks,
)
from .config import TaskEngineConfig
from .scoring import build_breakdown, estimate_duration, owner_suggestions
from .text import matched_modules, similarity

DRAFT_ALGORITHM = "task-draft/v1"
TASK_ALGORITHM = "task-sync/v1"
RAW_TEXT_MIN = 3
RAW_TEXT_MAX = 2000
EFFORT_LIMIT = 1000.0
RISK_WINDOW_DAYS = 90
RECENT_WINDOW_DAYS = 30
CLOSED_STATUSES = frozenset({"done", "closed", "completed", "resolved"})
SUBTASK_MIN = 1
SUBTASK_ESTIMATE_STEP = 0.5
SUBTASK_ESTIMATE_CAP = 5.0
SORT_FIELDS = ("created_at", "title", "planned_finish")
OWNER_SUGGESTION_LIMIT = 5


def _as_aware(moment: datetime | None) -> datetime | None:
    """SQLite 取回的时间没有时区，比较前先补成 Asia/Shanghai。"""
    if moment is None:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=TZ)


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str) and len(value) >= 10:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


@dataclass(slots=True)
class _SubtaskOutcome:
    subtasks: list[SubtaskDraft] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    degraded: bool = False
    unsplittable: list[str] = field(default_factory=list)
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int | None = None
    used_llm: bool = False


class TaskDraftService:
    """六个用例的唯一入口（docs/21 §21.3）。"""

    def __init__(
        self,
        *,
        drafts: TaskDraftRepository,
        projects: ProjectRepository,
        users: UserRepository,
        tasks: PlaneTaskRepository,
        idem: IdempotencyRepository,
        llm: LLMProvider,
        memory: MemoryAdapter,
        plane: PlaneConnector,
        clock: Clock,
        config: TaskEngineConfig,
        runs: AgentRunRepository | None = None,
        members: WorkspaceMemberRepository | None = None,
    ) -> None:
        self.drafts = drafts
        self.projects = projects
        self.users = users
        self.tasks = tasks
        self.idem = idem
        self.llm = llm
        self.memory = memory
        self.plane = plane
        self.clock = clock
        self.config = config
        # 文档签名未列出，但拆条留痕与负责人候选需要它们。
        self.runs = runs
        self.members = members

    # ---- 1. 生成草案 ----

    async def create_draft(
        self, *, workspace_id: uuid.UUID, actor_id: uuid.UUID, req: TaskDraftRequest
    ) -> TaskDraft:
        text = (req.raw_text or "").strip()
        if len(text) < RAW_TEXT_MIN or len(text) > RAW_TEXT_MAX:
            raise raw_text_invalid(length=len(text))

        project = await self.projects.get(req.project_id)
        if project is None:
            raise draft_or_task_not_found("项目不存在或不属于当前 Workspace")

        now = self.clock.now()
        today = now.date()
        notes: list[str] = []
        degraded = False

        context_refs: list[SourceRef] = [
            SourceRef(type="user_input", id=str(actor_id)),
            SourceRef(type="platform_project", id=str(project.id), label=project.code),
        ]
        try:
            hits = await self.memory.search(workspace_id=workspace_id, query=text, top_k=5)
            for hit in hits.items[:5]:
                context_refs.append(
                    SourceRef(type="memory_item", id=str(hit.memory_id), label=hit.memory_type)
                )
            degraded = degraded or bool(hits.degraded)
            if hits.degraded:
                notes.append("memory_degraded")
        except Exception:  # noqa: BLE001 — 记忆不可用只降级，不阻断
            degraded = True
            notes.append("memory_unavailable")

        plane_tasks = await self._plane_tasks(workspace_id, project)
        if plane_tasks is None:
            plane_tasks = []
            degraded = True
            notes.append("plane_unavailable")

        delayed, closed = self._risk_metrics(plane_tasks, today)

        run = None
        if self.runs is not None:
            run = await self.runs.start(
                agent_name="task_engine",
                purpose="task_breakdown",
                model="rule",
                payload={"raw_text": text, "project_id": str(project.id)},
            )

        provisional, _ = build_breakdown(
            text=text,
            planned_finish=req.planned_finish,
            today=today,
            dependency_edges=0,
            delayed=delayed,
            closed=closed,
            weights=self.config.priority_weights,
        )
        outcome = await self._generate_subtasks(
            workspace_id=workspace_id, text=text, req=req, priority=provisional.priority
        )
        notes.extend(outcome.notes)
        degraded = degraded or outcome.degraded

        dependencies = detect_dependencies(
            raw_text=text,
            subtasks=outcome.subtasks,
            candidates=plane_tasks,
            threshold=self.config.dep_similarity_threshold,
        )
        breakdown, risk_degraded = build_breakdown(
            text=text,
            planned_finish=req.planned_finish,
            today=today,
            dependency_edges=len(dependencies),
            delayed=delayed,
            closed=closed,
            weights=self.config.priority_weights,
        )
        degraded = degraded or risk_degraded
        if risk_degraded:
            notes.append("risk_sample_small")
        if breakdown.priority != provisional.priority and not outcome.used_llm:
            refreshed = rule_breakdown(
                text, parent_priority=breakdown.priority, subtask_max=self.config.subtask_max
            )
            outcome.subtasks = refreshed.subtasks
            notes.extend(refreshed.notes)
            degraded = degraded or refreshed.degraded

        duration: DurationEstimate | None = None
        try:
            duration = estimate_duration(
                remaining_effort=req.remaining_effort,
                subtask_estimates=[item.estimate_days for item in outcome.subtasks],
                productivity=self._productivity(plane_tasks, today),
                productivity_fallback=self.config.productivity_fallback,
                productivity_default=self.config.productivity_default,
                epsilon=self.config.epsilon,
                cap_days=self.config.duration_cap_days,
                today=today,
                planned_finish=req.planned_finish,
            )
            notes.extend(duration.notes)
            degraded = degraded or duration.degraded
        except AppError as error:
            if error.code != INSUFFICIENT_DATA:
                raise
            degraded = True
            notes.append("duration_insufficient")

        suggestions, owner_degraded = await self._owner_suggestions(
            workspace_id=workspace_id,
            project=project,
            text=text,
            plane_tasks=plane_tasks,
            today=today,
        )
        degraded = degraded or owner_degraded
        if owner_degraded:
            notes.append("owner_data_degraded")

        quality = DataQuality(
            level="low" if degraded else "high",
            missing=["duration"] if duration is None else [],
            notes=notes,
        )
        trace = Trace(
            algorithm_version=DRAFT_ALGORITHM,
            computed_at=now,
            sources=context_refs,
            data_quality=quality,
        )

        row = TaskDraftRow(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            project_id=project.id,
            raw_text=text,
            status=DraftStatus.GENERATED.value,
            subtasks=[item.model_dump(mode="json") for item in outcome.subtasks],
            breakdown=breakdown.model_dump(mode="json"),
            duration=duration.model_dump(mode="json") if duration is not None else None,
            dependencies=[edge.model_dump(mode="json") for edge in dependencies],
            owner_suggestions=[item.model_dump(mode="json") for item in suggestions],
            edited_fields=[],
            degraded=degraded,
            version=1,
            expires_at=now + timedelta(hours=self.config.draft_ttl_hours),
            planned_finish=req.planned_finish,
            remaining_effort=req.remaining_effort,
            skill_tags=list(req.skill_tags),
            use_llm=bool(req.use_llm),
            context_refs=[ref.model_dump(mode="json") for ref in context_refs],
            trace=trace.model_dump(mode="json"),
            run_id=run.id if run is not None else None,
        )
        await self.drafts.insert_draft(row)

        if self.runs is not None and run is not None:
            await self.runs.finish(
                run,
                status="degraded" if degraded else "succeeded",
                output={"subtasks": len(outcome.subtasks), "notes": notes},
                tokens_in=outcome.tokens_in,
                tokens_out=outcome.tokens_out,
                latency_ms=outcome.latency_ms,
                degraded=degraded,
                finished_at=self.clock.now(),
            )
        return self._to_dto(row)

    # ---- 2. 读取草案 ----

    async def get_draft(self, *, workspace_id: uuid.UUID, draft_id: uuid.UUID) -> TaskDraft:
        row = await self.drafts.require_draft(draft_id)
        await self._expire_if_needed(row)
        return self._to_dto(row)

    async def list_drafts(
        self,
        *,
        workspace_id: uuid.UUID,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[TaskDraft], int]:
        """草案分页列表（追加式补充：docs/26 §「草案列表」页要求的读接口）。

        只读：刻意**不**调用 `_expire_if_needed`，避免列表接口顺手改状态
        （过期语义仍由 `get_draft`/`update_draft` 在读写单条时给出 40001）。
        是否过期看 DTO 的 `expires_at`，不在列表里改写 `status`。
        """
        rows, total = await self.drafts.page_drafts(status=status, page=page, page_size=page_size)
        return [self._to_dto(row) for row in rows], total

    # ---- 3. 编辑草案 ----

    async def update_draft(
        self,
        *,
        workspace_id: uuid.UUID,
        draft_id: uuid.UUID,
        actor_id: uuid.UUID,
        patch: DraftPatch,
        expected_version: int,
    ) -> TaskDraft:
        row = await self.drafts.require_draft(draft_id)
        await self._expire_if_needed(row)  # 40001 优先于状态判定

        if row.status in (DraftStatus.SYNCED.value,):
            raise draft_transition_illegal("草案已同步，不能再修改", current=row.status)
        if row.status in (DraftStatus.CONFIRMED.value, DraftStatus.SYNC_FAILED.value):
            raise draft_not_editable(row.status)
        if expected_version != row.version:
            raise draft_transition_illegal(
                f"草案版本已变化：期望 {expected_version}，当前 {row.version}",
                current=row.status,
                expected_version=expected_version,
                actual_version=row.version,
            )
        if patch.raw_text is not None:
            raise field_permission_denied("raw_text")
        if patch.project_id is not None:
            raise field_permission_denied("project_id")

        subtasks = [
            SubtaskDraft.model_validate(item) for item in (row.subtasks or [])
        ]
        index = {item.seq: item for item in subtasks}
        edited: list[str] = []

        removed = set(patch.removed_seqs)
        for seq in removed:
            if seq not in index:
                raise subtask_set_invalid(f"待删除子任务不存在：seq={seq}", seq=seq, field="removed_seqs")

        for item in patch.subtasks:
            if item.seq not in index:
                raise subtask_set_invalid(
                    f"待修改子任务不存在：seq={item.seq}", seq=item.seq, field="subtasks"
                )
            target = index[item.seq]
            if item.title is not None:
                target.title = item.title.strip()
                edited.append(f"subtasks.{item.seq}.title")
            if item.acceptance_criteria is not None:
                target.acceptance_criteria = item.acceptance_criteria.strip()
                edited.append(f"subtasks.{item.seq}.acceptance_criteria")
            if item.estimate_days is not None:
                self._check_estimate(item.estimate_days, seq=item.seq)
                target.estimate_days = float(item.estimate_days)
                edited.append(f"subtasks.{item.seq}.estimate_days")
            if item.owner_user_id is not None:
                await self._ensure_member(item.owner_user_id)
                target.owner_user_id = item.owner_user_id
                edited.append(f"subtasks.{item.seq}.owner_user_id")
            if item.priority is not None:
                target.priority = item.priority
                edited.append(f"subtasks.{item.seq}.priority")

        kept = [item for item in subtasks if item.seq not in removed]
        if removed:
            edited.append("removed_seqs")
        if not SUBTASK_MIN <= len(kept) <= self.config.subtask_max:
            raise subtask_set_invalid(
                f"子任务数量必须在 {SUBTASK_MIN}—{self.config.subtask_max} 之间", count=len(kept)
            )

        breakdown = PriorityBreakdown.model_validate(row.breakdown or {})
        if patch.priority_override is not None:
            breakdown.priority = patch.priority_override
            edited.append("priority_override")

        duration = (
            DurationEstimate.model_validate(row.duration) if row.duration else None
        )
        if patch.planned_finish is not None:
            row.planned_finish = patch.planned_finish
            if duration is not None:
                duration.planned_finish = patch.planned_finish
                duration.delay_days = round(
                    max(0.0, float((duration.predicted_finish - patch.planned_finish).days)), 1
                )
                duration.notes = [note for note in duration.notes if note != "no_planned_finish"]
            edited.append("planned_finish")

        row.subtasks = [item.model_dump(mode="json") for item in kept]
        row.breakdown = breakdown.model_dump(mode="json")
        row.duration = duration.model_dump(mode="json") if duration is not None else None
        row.edited_fields = list(dict.fromkeys(list(row.edited_fields or []) + edited))
        row.status = DraftStatus.EDITED.value
        row.version = row.version + 1
        await self.drafts.save(row)
        return self._to_dto(row)

    # ---- 4. 确认并同步 ----

    async def confirm_and_sync(
        self,
        *,
        workspace_id: uuid.UUID,
        draft_id: uuid.UUID,
        actor_id: uuid.UUID,
        req: DraftConfirmRequest,
        idempotency_key: str | None,
    ) -> TaskConfirmResult:
        if idempotency_key and idempotency_key != req.idempotency_key:
            raise validation("Idempotency-Key 头部与请求体 idempotency_key 不一致")

        row = await self.drafts.locked(draft_id)
        # 过期必须落库后再抛 40001：`session_scope()` 异常即回滚，只 save 不 commit 会丢掉 expired。
        await self._expire_if_needed(row)
        if row.status == DraftStatus.EXPIRED.value:
            raise draft_expired(_as_aware(row.expires_at))

        request_hash = self.idem.fingerprint(req.model_dump(mode="json"))
        # 幂等重放先于状态检查（docs/21 §21.9）：已 synced/confirmed 的草案用同一
        # Idempotency-Key 重发必须拿到首次结果，否则重试就成了 40005/40007。
        key, stored_hash, snapshot = self.idem.record_of(row)
        if key and key == req.idempotency_key:
            if stored_hash == request_hash and snapshot:
                return TaskConfirmResult.model_validate(snapshot)
            raise idempotency_conflict("同一 Idempotency-Key 的确认载荷不一致")
        if key or row.status in (DraftStatus.CONFIRMED.value, DraftStatus.SYNCED.value):
            raise draft_already_confirmed(row.status, req.idempotency_key)

        if req.expected_version != row.version:
            raise draft_transition_illegal(
                f"草案版本已变化：期望 {req.expected_version}，当前 {row.version}",
                current=row.status,
                expected_version=req.expected_version,
                actual_version=row.version,
            )

        subtasks = [SubtaskDraft.model_validate(item) for item in (row.subtasks or [])]
        index = {item.seq: item for item in subtasks}
        for seq, owner_id in req.owner_overrides.items():
            if seq not in index:
                raise subtask_set_invalid(f"待指派子任务不存在：seq={seq}", seq=seq)
            await self._ensure_member(owner_id)
            index[seq].owner_user_id = owner_id
        for seq, value in req.estimate_overrides.items():
            if seq not in index:
                raise subtask_set_invalid(f"待改估时子任务不存在：seq={seq}", seq=seq)
            self._check_estimate(value, seq=seq)
            index[seq].estimate_days = float(value)
        for seq in req.removed_seqs:
            if seq not in index:
                raise subtask_set_invalid(f"待删除子任务不存在：seq={seq}", seq=seq)
        kept = [item for item in subtasks if item.seq not in set(req.removed_seqs)]
        if not SUBTASK_MIN <= len(kept) <= self.config.subtask_max:
            raise subtask_set_invalid(
                f"子任务数量必须在 {SUBTASK_MIN}—{self.config.subtask_max} 之间", count=len(kept)
            )

        breakdown = PriorityBreakdown.model_validate(row.breakdown or {})
        if req.priority_override is not None:
            breakdown.priority = req.priority_override

        row.subtasks = [item.model_dump(mode="json") for item in kept]
        row.breakdown = breakdown.model_dump(mode="json")
        row.status = DraftStatus.CONFIRMED.value
        row.version = row.version + 1
        await self.idem.record(row, key=req.idempotency_key, request_hash=request_hash)
        await self.drafts.save(row)

        project = await self.projects.get(row.project_id) if row.project_id else None
        project_external_id = await self.tasks.project_external_id(project)
        if project_external_id is None:
            raise draft_or_task_not_found("项目不存在或不属于当前 Workspace")

        user_map = await self._member_user_map()
        writes = [
            TaskWriteDTO(
                title=item.title,
                project_external_id=project_external_id,
                external_key=f"bf:{row.id}:{item.seq}",
                description=item.acceptance_criteria,
                assignee=(user_map[item.owner_user_id].display_name if item.owner_user_id in user_map else None),
                due_date=row.planned_finish.isoformat() if row.planned_finish else None,
                estimate_days=item.estimate_days,
            )
            for item in kept
        ]
        try:
            created = await self.plane.create_tasks(
                workspace_id=workspace_id,
                tasks=writes,
            )
        except Exception as error:  # noqa: BLE001 — Plane 失败必须落 sync_failed 再抛 40008
            row.status = DraftStatus.SYNC_FAILED.value
            row.version = row.version + 1
            await self.drafts.save(row)
            await self.drafts.commit()
            raise plane_sync_failed(
                "Plane 写入失败，草案保留为 sync_failed 可重试", reason=str(error)
            ) from error

        external = {task.external_key: task for task in created if task.external_key}
        tasks: list[TaskDTO] = []
        mapping: list[SourceRef] = []
        for item in kept:
            external_key = f"bf:{row.id}:{item.seq}"
            plane_task = external.get(external_key)
            if plane_task is None:
                continue
            await self.tasks.put_task(
                external_id=plane_task.external_id,
                external_key=external_key,
                draft_id=row.id,
                raw_payload={
                    "title": item.title,
                    "priority": item.priority.value,
                    "owner_user_id": str(item.owner_user_id) if item.owner_user_id else None,
                    "status": plane_task.status,
                    "project_external_id": plane_task.project_external_id,
                    "project_code": project.code if project is not None else None,
                    "estimate_days": plane_task.estimate_days,
                    "due_date": plane_task.due_date,
                    "draft_id": str(row.id),
                    "seq": item.seq,
                },
            )
            tasks.append(
                TaskDTO(
                    id=plane_task.external_id,
                    workspace_id=workspace_id,
                    project_id=row.project_id,
                    title=item.title,
                    description=item.acceptance_criteria,
                    status=plane_task.status,
                    priority=item.priority,
                    owner_user_id=item.owner_user_id,
                    estimate_days=item.estimate_days,
                    planned_finish=row.planned_finish,
                    draft_id=row.id,
                    trace=self._task_trace(row, plane_task.external_id),
                )
            )
            mapping.append(
                SourceRef(type="plane_task", id=plane_task.external_id, label=external_key)
            )

        row.status = DraftStatus.SYNCED.value
        row.version = row.version + 1
        result = TaskConfirmResult(
            draft_id=row.id,
            status=DraftStatus.SYNCED,
            sync_state=SyncState.SYNCED,
            tasks=tasks,
            mapping=mapping,
            trace=Trace(
                algorithm_version=TASK_ALGORITHM,
                computed_at=self.clock.now(),
                sources=mapping,
                data_quality=DataQuality(level="high" if len(tasks) == len(kept) else "medium"),
            ),
        )
        await self.idem.record(
            row,
            key=req.idempotency_key,
            request_hash=request_hash,
            response=result.model_dump(mode="json"),
        )
        await self.drafts.save(row)
        await self.drafts.commit()
        return result

    # ---- 5. 任务列表 ----

    async def list_tasks(self, *, workspace_id: uuid.UUID, query: TaskListQuery) -> tuple[list[TaskDTO], int]:
        external_id = None
        if query.project_id is not None:
            project = await self.projects.get(query.project_id)
            if project is None:
                raise draft_or_task_not_found("项目不存在或不属于当前 Workspace")
            external_id = await self.tasks.project_external_id(project)
        try:
            rows = await self.plane.list_tasks(
                workspace_id=workspace_id, project_external_id=external_id or ""
            )
        except Exception as error:  # noqa: BLE001 — 读 Plane 失败按依赖不可用处理
            raise dependency_unavailable("plane", "Plane 任务列表不可用") from error

        mapping = await self.tasks.tasks_by_external_id()
        project_ids = await self._project_ids()
        items: list[TaskDTO] = []
        for task in rows:
            dto = self._to_task_dto(
                workspace_id=workspace_id,
                task=task,
                mapping=mapping.get(task.external_id),
                project_ids=project_ids,
            )
            if query.status and dto.status not in query.status:
                continue
            if query.priority and dto.priority not in query.priority:
                continue
            if query.owner_user_id is not None and dto.owner_user_id != query.owner_user_id:
                continue
            if query.q and query.q.strip().lower() not in dto.title.lower():
                continue
            items.append(dto)

        items.sort(key=lambda item: self._sort_key(item, query.sort))
        total = len(items)
        page = max(1, query.page)
        page_size = min(100, max(1, query.page_size))
        start = (page - 1) * page_size
        return items[start : start + page_size], total

    # ---- 6. 任务详情 ----

    async def get_task(self, *, workspace_id: uuid.UUID, task_id: str) -> TaskDTO:
        mapping = await self.tasks.by_external_id(task_id)
        try:
            task = await self.plane.get_task(workspace_id=workspace_id, external_id=task_id)
        except Exception as error:  # noqa: BLE001
            raise dependency_unavailable("plane", "Plane 任务详情不可用") from error
        if task is None:
            if mapping is None:
                raise task_not_found(task_id)
            task = PlaneTask(
                external_id=task_id,
                title=str((mapping.raw_payload or {}).get("title") or task_id),
                project_external_id=str((mapping.raw_payload or {}).get("project_external_id") or ""),
                status=str((mapping.raw_payload or {}).get("status") or "todo"),
            )
        return self._to_task_dto(
            workspace_id=workspace_id,
            task=task,
            mapping=mapping,
            project_ids=await self._project_ids(),
        )

    # ---- 内部：草案持久化与状态 ----

    async def _expire_if_needed(self, row: TaskDraftRow, *, commit: bool = True) -> None:
        if row.status not in (DraftStatus.GENERATED.value, DraftStatus.EDITED.value):
            return
        expires_at = _as_aware(row.expires_at)
        if expires_at is not None and self.clock.now() >= expires_at:
            row.status = DraftStatus.EXPIRED.value
            await self.drafts.save(row)
            if commit:
                await self.drafts.commit()
            raise draft_expired(expires_at)

    def _to_dto(self, row: TaskDraftRow) -> TaskDraft:
        trace_payload = dict(row.trace or {})
        trace_payload.setdefault("algorithm_version", DRAFT_ALGORITHM)
        trace_payload.setdefault("computed_at", _as_aware(row.created_at) or self.clock.now())
        return TaskDraft(
            id=row.id,
            workspace_id=row.workspace_id,
            project_id=row.project_id,
            raw_text=row.raw_text,
            status=DraftStatus(row.status),
            subtasks=[SubtaskDraft.model_validate(item) for item in (row.subtasks or [])],
            priority=PriorityBreakdown.model_validate(row.breakdown or {}),
            duration=DurationEstimate.model_validate(row.duration) if row.duration else None,
            dependencies=[DependencyEdge.model_validate(item) for item in (row.dependencies or [])],
            owner_suggestions=row.owner_suggestions or [],
            context_refs=row.context_refs or [],
            edited_fields=list(row.edited_fields or []),
            degraded=bool(row.degraded),
            version=row.version,
            expires_at=_as_aware(row.expires_at) or self.clock.now(),
            trace=Trace.model_validate(trace_payload),
        )

    # ---- 内部：拆条 ----

    async def _generate_subtasks(
        self, *, workspace_id: uuid.UUID, text: str, req: TaskDraftRequest, priority: Priority
    ) -> _SubtaskOutcome:
        if req.use_llm:
            try:
                result = await self.llm.complete(
                    purpose="task_breakdown",
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "你是任务拆分助手：把中文需求拆成 1—12 条可执行子任务，"
                                "每条形如 JSON，字段为 title/acceptance_criteria/estimate_days/priority。"
                            ),
                        },
                        {"role": "user", "content": text},
                    ],
                    json_schema=SubtaskDraftListSchema.model_json_schema(),
                    timeout_s=30.0,
                    temperature=0.2,
                )
            except Exception:  # noqa: BLE001 — LLM 不可用一律降级到规则
                result = None
            if result is not None and result.data is not None:
                validated = validate_llm_subtasks(result.data, subtask_max=self.config.subtask_max)
                if validated is not None and validated.subtasks:
                    return _SubtaskOutcome(
                        subtasks=validated.subtasks,
                        notes=validated.notes,
                        degraded=validated.degraded or result.degraded,
                        model=result.model,
                        tokens_in=result.tokens_in,
                        tokens_out=result.tokens_out,
                        latency_ms=result.latency_ms,
                        used_llm=True,
                    )
            rules = rule_breakdown(text, parent_priority=priority, subtask_max=self.config.subtask_max)
            return _SubtaskOutcome(
                subtasks=rules.subtasks,
                notes=[*rules.notes, "llm_fallback"],
                degraded=True,
                unsplittable=rules.unsplittable,
            )
        rules = rule_breakdown(text, parent_priority=priority, subtask_max=self.config.subtask_max)
        return _SubtaskOutcome(
            subtasks=rules.subtasks,
            notes=list(rules.notes),
            degraded=rules.degraded,
            unsplittable=rules.unsplittable,
        )

    # ---- 内部：Plane 读数 ----

    async def _plane_tasks(self, workspace_id: uuid.UUID, project: Project) -> list[PlaneTask] | None:
        external_id = await self.tasks.project_external_id(project)
        try:
            return await self.plane.list_tasks(
                workspace_id=workspace_id, project_external_id=external_id or ""
            )
        except Exception:  # noqa: BLE001
            return None

    def _risk_metrics(self, tasks: list[PlaneTask], today: date) -> tuple[int, int]:
        """近 90 天关闭任务数与延期数；Plane 快照缺完成时间时按 0 样本处理。"""
        window_start = today - timedelta(days=RISK_WINDOW_DAYS)
        closed = 0
        delayed = 0
        for task in tasks:
            raw = task.raw or {}
            completed_at = _parse_datetime(raw.get("completed_at"))
            if task.status not in CLOSED_STATUSES or completed_at is None:
                continue
            if completed_at.date() < window_start:
                continue
            closed += 1
            due = _parse_date(task.due_date) or _parse_date(raw.get("due_date"))
            if due is not None and completed_at.date() > due:
                delayed += 1
        return delayed, closed

    def _productivity(self, tasks: list[PlaneTask], today: date) -> float | None:
        """§21.4.7：Σ 已完成量 / Σ 活跃天；数据不足返回 None 由配置兜底。"""
        window_start = today - timedelta(days=RISK_WINDOW_DAYS)
        effort = 0.0
        days: set[date] = set()
        for task in tasks:
            raw = task.raw or {}
            completed_at = _parse_datetime(raw.get("completed_at"))
            if task.status not in CLOSED_STATUSES or completed_at is None:
                continue
            if completed_at.date() < window_start:
                continue
            effort += float(task.estimate_days or 0.0)
            days.add(completed_at.date())
        if effort <= 0 or not days:
            return None
        return effort / len(days)

    # ---- 内部：负责人候选 ----

    async def _owner_suggestions(
        self,
        *,
        workspace_id: uuid.UUID,
        project: Project,
        text: str,
        plane_tasks: list[PlaneTask],
        today: date,
    ) -> tuple[list, bool]:
        if self.members is None:
            return [], True
        try:
            members = await self.members.list_members()
            user_map = await self.members.user_map()
        except Exception:  # noqa: BLE001
            return [], True
        if not members:
            return [], False

        settings = project.settings or {}
        skill_map: dict[str, Any] = settings.get("member_skills") or {}
        module_tags = set(matched_modules(text))
        candidates: list[dict[str, Any]] = []
        for member in members:
            user: User | None = user_map.get(member.user_id)
            if user is None or not user.is_active:
                continue
            assignee_keys = {str(user.id), user.display_name}
            open_tasks = sum(
                1
                for task in plane_tasks
                if task.status not in CLOSED_STATUSES and (task.assignee or "") in assignee_keys
            )
            recent_similar = 0
            for task in plane_tasks:
                if task.status not in CLOSED_STATUSES or (task.assignee or "") not in assignee_keys:
                    continue
                completed_at = _parse_datetime((task.raw or {}).get("completed_at"))
                if completed_at is None or (today - completed_at.date()).days > RECENT_WINDOW_DAYS:
                    continue
                if similarity(task.title, text) >= self.config.dep_similarity_threshold:
                    recent_similar += 1
            candidates.append(
                {
                    "user_id": user.id,
                    "display_name": user.display_name,
                    "skill_tags": set(skill_map.get(str(user.id)) or ()),
                    "open_tasks": open_tasks,
                    "recent_similar": recent_similar,
                }
            )
        if not candidates:
            return [], False
        scored = owner_suggestions(
            candidates=candidates,
            module_tags=module_tags,
            required_tags=set(),
            load_cap=self.config.load_cap,
        )
        return scored[:OWNER_SUGGESTION_LIMIT], False

    # ---- 内部：任务 DTO ----

    async def _project_ids(self) -> dict[str, uuid.UUID]:
        """Plane 项目外部 id → 本地项目 id：`TaskDTO.project_id` 只能这样回填。"""
        result: dict[str, uuid.UUID] = {}
        try:
            rows = await self.projects.list_by_status()
        except Exception:  # noqa: BLE001
            return result
        for project in rows:
            external = await self.tasks.project_external_id(project)
            if external:
                result[external] = project.id
        return result

    def _to_task_dto(
        self,
        *,
        workspace_id: uuid.UUID,
        task: PlaneTask,
        mapping: Any,
        project_ids: dict[str, uuid.UUID] | None = None,
    ) -> TaskDTO:
        payload = dict((getattr(mapping, "raw_payload", None) or {})) if mapping is not None else {}
        priority_value = payload.get("priority")
        owner_value = payload.get("owner_user_id")
        draft_value = payload.get("draft_id") or (
            str(mapping.internal_id) if mapping is not None and mapping.internal_id else None
        )
        project_id = (project_ids or {}).get(task.project_external_id)
        return TaskDTO(
            id=task.external_id,
            workspace_id=workspace_id,
            project_id=project_id,
            title=task.title,
            description=payload.get("description"),
            status=task.status,
            priority=Priority(priority_value) if priority_value else None,
            owner_user_id=uuid.UUID(str(owner_value)) if owner_value else None,
            estimate_days=task.estimate_days,
            planned_finish=_parse_date(task.due_date),
            draft_id=uuid.UUID(str(draft_value)) if draft_value else None,
            trace=self._task_trace_row(task),
        )

    def _task_trace_row(self, task: PlaneTask) -> Trace:
        return Trace(
            algorithm_version=TASK_ALGORITHM,
            computed_at=self.clock.now(),
            sources=[SourceRef(type="plane_task", id=task.external_id)],
        )

    def _task_trace(self, row: TaskDraftRow, external_id: str) -> Trace:
        return Trace(
            algorithm_version=TASK_ALGORITHM,
            computed_at=self.clock.now(),
            sources=[SourceRef(type="plane_task", id=external_id)],
        )

    def _sort_key(self, item: TaskDTO, sort: str | None) -> tuple:
        field_name = (sort or "-created_at").lstrip("-")
        descending = not (sort or "-created_at").startswith("-")
        if field_name not in SORT_FIELDS:
            field_name, descending = "created_at", True
        if field_name == "title":
            return (0 if descending else 1, item.title, item.id)
        if field_name == "planned_finish":
            return (0 if descending else 1, item.planned_finish or date.max, item.id)
        # Plane 快照没有创建时间：按外部 id 排序保证稳定（同 created_at 的退化处理）。
        return (0 if descending else 1, item.id)

    # ---- 内部：校验辅助 ----

    def _check_estimate(self, value: float, *, seq: int) -> None:
        if value <= 0 or value > SUBTASK_ESTIMATE_CAP:
            raise subtask_set_invalid(
                f"子任务估时必须在 (0, {SUBTASK_ESTIMATE_CAP}] 之间", seq=seq, estimate_days=value
            )
        doubled = value / SUBTASK_ESTIMATE_STEP
        if abs(doubled - round(doubled)) > 1e-9:
            raise subtask_set_invalid(
                f"子任务估时必须是 {SUBTASK_ESTIMATE_STEP} 的倍数", seq=seq, estimate_days=value
            )

    async def _ensure_member(self, user_id: uuid.UUID) -> None:
        if self.members is None:
            return
        member = await self.members.by_user(user_id)
        if member is None:
            raise owner_not_in_workspace(user_id)

    async def _member_user_map(self) -> dict[uuid.UUID, User]:
        if self.members is None:
            return {}
        try:
            return await self.members.user_map()
        except Exception:  # noqa: BLE001
            return {}


__all__ = ["DRAFT_ALGORITHM", "TaskDraftService"]

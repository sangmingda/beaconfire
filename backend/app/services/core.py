"""核心域服务（M02）：Workspace 概览 / 成员 / 项目（docs/19 §19.3，docs/20 §20.4）。

职责边界：
- 只读投影，不写任何业务状态；会话与查询全部交给仓储层，本文件不出现 `select`；
- 任务真值取自 `integration.external_objects.raw_payload`（object_type = plane_task），
  没有快照的项目 `task_count = 0` 并打 `data_quality.insufficient` 标记；
- 时间统一走注入时钟（docs/20 §20.9：一次请求一个 now）。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from ..core.clock import TZ, Clock, get_clock
from ..core.errors import not_found, validation
from ..models.core import Project, User, Workspace
from ..models.integration import ExternalObject
from ..repositories.core import ProjectRepository, WorkspaceMemberRepository
from ..repositories.integration import ExternalObjectRepository
from ..schemas.common import page_params, paginate
from ..schemas.core import (
    PROJECT_STATUSES,
    DataQuality,
    MemberDTO,
    ProjectDTO,
    WorkspaceCurrentDTO,
)

#: Plane 侧关闭态（小写比较），决定「未完成任务」口径
CLOSED_STATUSES: frozenset[str] = frozenset({"done", "completed", "cancelled", "canceled"})
#: 真正计入「已完成」的状态（不含取消）
DONE_STATUSES: frozenset[str] = frozenset({"done", "completed"})
TASK_OBJECT_TYPE = "plane_task"


def aware(value: datetime | None) -> datetime | None:
    """SQLite 不存时区，读回来是 naive；统一按 Asia/Shanghai 补上，避免 DTO 校验失败。"""
    if value is None:
        return None
    return value.replace(tzinfo=TZ) if value.tzinfo is None else value


def as_date(value: Any) -> date | None:
    """解析快照里的日期：既兼容 `YYYY-MM-DD` 字符串，也兼容 datetime/date 对象。"""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


@dataclass(slots=True)
class TaskSnapshot:
    """一条 Plane 任务快照的投影（仅取聚合需要的字段）。"""

    external_id: str
    external_key: str | None
    title: str
    status: str
    project_code: str
    assignee: str | None = None
    due_date: date | None = None
    estimate_days: float | None = None

    @property
    def is_done(self) -> bool:
        return self.status.lower() in DONE_STATUSES

    @property
    def is_open(self) -> bool:
        return self.status.lower() not in CLOSED_STATUSES


@dataclass(slots=True)
class TaskStats:
    """按项目汇总的任务计数。"""

    total: int = 0
    done: int = 0
    open: int = 0
    overdue: int = 0
    by_status: dict[str, int] = field(default_factory=dict)


def parse_task(row: ExternalObject) -> TaskSnapshot:
    """把 `ExternalObject.raw_payload` 解析成任务投影（字段缺失一律降级为空）。"""
    raw: dict[str, Any] = dict(row.raw_payload or {})
    key = row.external_key or ""
    code = str(raw.get("project_code") or key.split(":")[0] or "").upper()
    estimate = raw.get("estimate_days")
    return TaskSnapshot(
        external_id=row.external_id,
        external_key=row.external_key,
        title=str(raw.get("title") or row.external_key or row.external_id),
        status=str(raw.get("status") or "todo"),
        project_code=code,
        assignee=str(raw["assignee"]) if raw.get("assignee") else None,
        due_date=as_date(raw.get("due_date")),
        estimate_days=float(estimate) if estimate is not None else None,
    )


class CoreService:
    """核心域只读服务：Workspace 概览、成员列表、项目列表与详情。"""

    def __init__(self, session: Any, workspace: Workspace, clock: Clock | None = None) -> None:
        self.session = session
        self.workspace = workspace
        self.clock = clock or get_clock()
        self.project_repo = ProjectRepository(session, workspace.id)
        self.member_repo = WorkspaceMemberRepository(session, workspace.id)
        self.object_repo = ExternalObjectRepository(session, workspace.id)

    # ---------- 任务快照 ----------

    async def task_rows(self) -> list[ExternalObject]:
        """读取本 Workspace 的全部 Plane 任务快照（一次查询，避免 N+1）。"""
        return await self.object_repo.list_by_type(TASK_OBJECT_TYPE)

    async def tasks(self) -> list[TaskSnapshot]:
        return [parse_task(row) for row in await self.task_rows()]

    @staticmethod
    def accumulate(stats: TaskStats, task: TaskSnapshot, today: date) -> None:
        """把一条任务累加进项目统计。"""
        stats.total += 1
        stats.by_status[task.status] = stats.by_status.get(task.status, 0) + 1
        if task.is_done:
            stats.done += 1
        if task.is_open:
            stats.open += 1
            if task.due_date is not None and task.due_date < today:
                stats.overdue += 1

    async def task_stats(self) -> dict[str, TaskStats]:
        """项目编码 → 任务统计；没有任何任务快照的项目不会出现在结果里。"""
        today = aware(self.clock.now()).date()
        stats: dict[str, TaskStats] = {}
        for task in await self.tasks():
            self.accumulate(stats.setdefault(task.project_code, TaskStats()), task, today)
        return stats

    # ---------- Workspace ----------

    async def current(self) -> WorkspaceCurrentDTO:
        """当前 Workspace 概览：成员数、项目数、时区。"""
        members = await self.member_repo.list_members()
        projects = await self.project_repo.list_all()
        settings = dict(self.workspace.settings or {})
        return WorkspaceCurrentDTO(
            id=self.workspace.id,
            name=self.workspace.name,
            slug=self.workspace.slug,
            owner_id=self.workspace.owner_id,
            timezone=str(settings.get("timezone") or "Asia/Shanghai"),
            member_count=len(members),
            project_count=len(projects),
            created_at=aware(self.workspace.created_at),
        )

    # ---------- 成员 ----------

    async def list_members(self, *, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        """只读成员分页视图：展示名 / 邮箱 / 角色。"""
        page, page_size = page_params(page, page_size)
        members = await self.member_repo.list_members()
        users = await self.member_repo.user_map()
        start = (page - 1) * page_size
        items = [self.member_dto(member, users.get(member.user_id)) for member in members[start : start + page_size]]
        return paginate(items, len(members), page, page_size)

    @staticmethod
    def member_dto(member: Any, user: User | None) -> MemberDTO:
        return MemberDTO(
            id=member.id,
            workspace_id=member.workspace_id,
            user_id=member.user_id,
            display_name=user.display_name if user is not None else "(未知成员)",
            email=user.email if user is not None else "",
            role=member.role,  # type: ignore[arg-type]
            is_default=bool(member.is_default),
            joined_at=aware(member.joined_at),
        )

    # ---------- 项目 ----------

    async def list_projects(self, *, status: str | None = None, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        """项目分页列表，支持 `status` 过滤；项目按 `code` 稳定排序。"""
        if status is not None and status not in PROJECT_STATUSES:
            raise validation("status 必须是 " + " / ".join(PROJECT_STATUSES) + " 之一", field="status")
        page, page_size = page_params(page, page_size)
        projects = await self.project_repo.list_by_status(status)
        stats = await self.task_stats()
        users = await self.member_repo.user_map()
        start = (page - 1) * page_size
        items = [self.project_dto(p, stats.get(p.code.upper()), users) for p in projects[start : start + page_size]]
        return paginate(items, len(projects), page, page_size)

    async def get_project(self, project_id: str | uuid.UUID) -> ProjectDTO:
        """项目详情；非法 UUID 与不存在都归为 10004，避免探测他人 Workspace。"""
        try:
            pid = uuid.UUID(str(project_id))
        except (ValueError, AttributeError, TypeError) as exc:
            raise not_found("项目不存在") from exc
        project = await self.project_repo.get(pid)
        if project is None:
            raise not_found("项目不存在")
        stats = await self.task_stats()
        users = await self.member_repo.user_map()
        return self.project_dto(project, stats.get(project.code.upper()), users)

    def project_dto(
        self,
        project: Project,
        stats: TaskStats | None,
        users: dict[uuid.UUID, User] | None = None,
    ) -> ProjectDTO:
        """组装项目 DTO；无任务快照时 `task_count = 0` 并标记数据不足。"""
        owner = (users or {}).get(project.owner_id) if project.owner_id else None
        insufficient = stats is None
        return ProjectDTO(
            id=project.id,
            workspace_id=project.workspace_id,
            code=project.code,
            name=project.name,
            status=project.status,  # type: ignore[arg-type]
            progress=float(project.progress or 0),
            owner_id=project.owner_id,
            owner_name=owner.display_name if owner is not None else None,
            start_date=project.start_date,
            due_date=project.due_date,
            task_count=stats.total if stats is not None else 0,
            open_task_count=stats.open if stats is not None else 0,
            created_at=aware(project.created_at),
            updated_at=aware(project.updated_at),
            data_quality=DataQuality(
                insufficient=insufficient,
                level="low" if insufficient else "high",
                missing=["task"] if insufficient else [],
                notes=["该项目暂无 Plane 任务快照，任务数按 0 呈现"] if insufficient else [],
            ),
        )

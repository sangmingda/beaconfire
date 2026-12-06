"""Dashboard 聚合服务（M10）：概览、按项目聚合、自然语言问答（docs/20 §20.4）。

只读聚合、单一 `now`；风险分只读 M05 快照不重算；任务真值来自 Plane 任务快照；仓储复用 `repositories/*`，不写裸 SQL。
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ..adapters.protocols import LLMProvider
from ..core.clock import TZ, Clock, get_clock
from ..core.errors import AppError
from ..models.collab import Meeting
from ..models.core import Project, Workspace
from ..models.risk import RiskSnapshot
from ..repositories.collab import MeetingRepository
from ..repositories.risk import AlertRepository, RiskSnapshotRepository
from ..schemas.common import SourceRef
from ..schemas.core import DataQuality
from ..schemas.dashboard import (RISK_LEVEL_LABELS, RISK_LEVELS, AlertItemDTO, BasisItemDTO, DashboardProjectsDTO,
                                 KpiDTO, OverviewDTO, OverviewProjectDTO, ProjectStatDTO, QueryAnswerDTO, RiskCountsDTO)
from .core import CoreService, TaskSnapshot, TaskStats, aware

#: 意图白名单：只有这四个能出答案（与 docs/20 §20.4 意图表有差异，见交付说明）
INTENT_WHITELIST: tuple[str, ...] = ("projects_overview", "risks_top", "tasks_overdue", "meetings_recent")
INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "projects_overview": ("项目", "进度", "完成率", "概况", "整体"), "risks_top": ("风险", "危险", "高危", "告警"),
    "tasks_overdue": ("逾期", "超期", "未完成", "待办", "任务"), "meetings_recent": ("会议", "纪要", "开会", "周会")}
#: 意图 → (指标键, 标签, 计算式)：结论里的 basis[] 直接引用，禁止在回答里另开口径
BASIS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "projects_overview": (("project_count", "项目总数", "count(core.projects)"),
                          ("active_projects", "进行中项目", "count(core.projects where status='active')"),
                          ("open_tasks", "未完成任务", "count(plane_task where status 未关闭)"),
                          ("overdue_tasks", "逾期任务", "count(plane_task where 未关闭 and due_date < today)")),
    "risks_top": (("risk_count", "风险快照数", "count(risk.risk_snapshots 每项目最新一条)"),),
    "tasks_overdue": (("overdue_tasks", "逾期任务数", "count(plane_task where 未关闭 and due_date < today)"),),
    "meetings_recent": (("meeting_count", "本周会议数", "count(collab.meetings where held_at >= 本周一)"),)}
TEMPLATES: dict[str, str] = {
    "projects_overview": "当前共 {project_count} 个项目（进行中 {active_projects} 个），未完成任务 {open_tasks} 个，其中逾期 {overdue_tasks} 个。",
    "risks_top": "共 {risk_count} 个项目有风险快照，暂无可排行的最高风险项目。",
    "tasks_overdue": "当前有 {overdue_tasks} 个逾期未完成任务。",
    "meetings_recent": "本周（周一起算）共 {meeting_count} 场会议。"}
UNSUPPORTED_TEXT = "这个问题暂不在可回答范围内，仅支持项目概况、风险排行、逾期任务、近期会议。"
QUERY_MAX_CHARS, LLM_TIMEOUT_S, RECENT_ALERT_LIMIT, TOP_ITEMS = 500, 8.0, 10, 5


def risk_fields(snapshot: RiskSnapshot | None) -> dict[str, Any]:
    """快照 → DTO 风险字段；无快照即 None，绝不补零分。"""
    if snapshot is None:
        return {"risk_score": None, "risk_level": None}
    return {"risk_score": round(float(snapshot.score), 1), "risk_level": RISK_LEVEL_LABELS.get(snapshot.level)}


@dataclass(slots=True)
class Board:
    """一次请求内复用的数据快照（概览 5 条查询，项目页 6 条）。"""
    projects: list[Project] = field(default_factory=list)
    tasks: list[TaskSnapshot] = field(default_factory=list)
    stats: dict[str, TaskStats] = field(default_factory=dict)
    snapshots: dict[uuid.UUID, RiskSnapshot] = field(default_factory=dict)
    alerts: list[Any] = field(default_factory=list)
    meetings: list[Meeting] = field(default_factory=list)
    users: dict[uuid.UUID, Any] = field(default_factory=dict)


class DashboardService:
    """Dashboard 只读聚合服务。"""

    def __init__(
        self, session: Any, workspace: Workspace, *, clock: Clock | None = None, llm: LLMProvider | None = None
    ) -> None:
        self.workspace, self.llm, self.clock = workspace, llm, clock or get_clock()
        self.core = CoreService(session, workspace, self.clock)
        self.snapshot_repo = RiskSnapshotRepository(session, workspace.id)
        self.alert_repo = AlertRepository(session, workspace.id)
        self.meeting_repo = MeetingRepository(session, workspace.id)

    def now(self) -> datetime:
        """请求内唯一时间源（docs/20 §20.9）。"""
        return aware(self.clock.now())

    def week_start(self, now: datetime) -> datetime:
        """本周一 00:00（Asia/Shanghai），「本周会议」的唯一口径。"""
        local = now.astimezone(TZ)
        return (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)

    async def load(self, now: datetime, *, with_users: bool = False) -> Board:
        """一次性加载聚合数据，避免 N+1：概览 5 条查询、项目页 6 条。"""
        board = Board()
        board.projects = await self.core.project_repo.list_by_status(None)
        board.tasks = await self.core.tasks()
        for task in board.tasks:
            self.core.accumulate(board.stats.setdefault(task.project_code, TaskStats()), task, now.date())
        board.snapshots = self.latest_snapshots(await self.snapshot_repo.list_all(self.snapshot_repo.query()))
        board.alerts = await self.alert_repo.list_open()
        meetings = await self.meeting_repo.list_all(self.meeting_repo.filtered())
        board.meetings = [item for item in meetings if item.held_at and self.week_start(now) <= aware(item.held_at)]
        board.users = await self.core.member_repo.user_map() if with_users else {}
        return board

    @staticmethod
    def latest_snapshots(rows: list[RiskSnapshot]) -> dict[uuid.UUID, RiskSnapshot]:
        """docs/20 §20.4.7：每项目取最新快照，`computed_at` 相同取 id 最大者。"""
        grouped: dict[uuid.UUID, list[RiskSnapshot]] = {}
        for row in rows:
            if row.project_id is not None:
                grouped.setdefault(row.project_id, []).append(row)
        return {key: max(items, key=lambda row: (aware(row.computed_at), row.id)) for key, items in grouped.items()}

    def quality(self, board: Board) -> DataQuality:
        """缺数据就用标记说话，不用 0 冒充（docs/20 §20.5）。"""
        missing = ["project"] if not board.projects else ([] if board.tasks else ["task"])
        notes = ["暂无 Plane 任务快照，任务类指标不可信"] if missing[-1:] == ["task"] else []
        if not board.snapshots:
            missing, notes = missing + ["risk_snapshot"], notes + ["暂无风险快照，风险分与风险分布缺省"]
        return DataQuality(insufficient=bool(missing), level="low" if missing else "high", missing=missing, notes=notes)

    def metrics(self, board: Board) -> dict[str, int]:
        """KPI 与问答共用的同一套口径，概览不许另算。"""
        stats = list(board.stats.values())
        return {"project_count": len(board.projects), "active_projects": sum(p.status == "active" for p in board.projects),
                "open_tasks": sum(item.open for item in stats), "overdue_tasks": sum(item.overdue for item in stats),
                "risk_count": len(board.snapshots), "meeting_count": len(board.meetings)}

    def overview_project(self, project: Project, board: Board) -> OverviewProjectDTO:
        """单个项目的概览行；无任务快照就当 0，并用 data_quality 声明不足。"""
        stats = board.stats.get(project.code.upper())
        return OverviewProjectDTO(id=project.id, code=project.code, name=project.name, status=project.status,
                                  progress=round(float(project.progress or 0), 2), due_date=project.due_date,
                                  task_total=stats.total if stats else 0, task_open=stats.open if stats else 0,
                                  **risk_fields(board.snapshots.get(project.id)))

    async def overview(self) -> OverviewDTO:
        """workspace + 项目列表 + KPI + 风险分布 + 任务状态分布 + 近期告警。"""
        now = self.now()
        board = await self.load(now)
        values = self.metrics(board)
        risks = RiskCountsDTO(**{level: [s.level for s in board.snapshots.values()].count(level) for level in RISK_LEVELS})
        by_status = Counter({status: sum(item.by_status.get(status, 0) for item in board.stats.values())
                             for status in {key for item in board.stats.values() for key in item.by_status}})
        recent = sorted(board.alerts, key=lambda alert: (aware(alert.created_at), alert.id), reverse=True)
        return OverviewDTO(
            workspace_id=self.workspace.id, workspace_name=self.workspace.name,
            timezone=str((self.workspace.settings or {}).get("timezone") or "Asia/Shanghai"),
            projects=[self.overview_project(project, board) for project in board.projects],
            kpis=KpiDTO(project_count=values["project_count"], active_projects=values["active_projects"],
                        open_tasks=values["open_tasks"], overdue_tasks=values["overdue_tasks"],
                        high_risk_count=risks.critical + risks.high, open_alerts=len(board.alerts),
                        meetings_this_week=values["meeting_count"]),
            risks=risks, tasks_by_status=dict(by_status),
            recent_alerts=[AlertItemDTO(id=alert.id, project_id=alert.project_id, level=alert.level, title=alert.title,
                                        status=alert.status, created_at=aware(alert.created_at))
                           for alert in recent[:RECENT_ALERT_LIMIT]],
            data_quality=self.quality(board), updated_at=now)

    async def projects(self) -> DashboardProjectsDTO:
        """每项目：DTO + 最新风险分 + 任务完成情况 + 未关闭告警数。"""
        now = self.now()
        board = await self.load(now, with_users=True)
        alerts = Counter(alert.project_id for alert in board.alerts if alert.project_id is not None)
        items = []
        for project in board.projects:
            stats = board.stats.get(project.code.upper())
            items.append(ProjectStatDTO(project=self.core.project_dto(project, stats, board.users),
                                        task_total=stats.total if stats else 0, task_done=stats.done if stats else 0,
                                        overdue=stats.overdue if stats else 0, open_alerts=alerts.get(project.id, 0),
                                        **risk_fields(board.snapshots.get(project.id))))
        return DashboardProjectsDTO(items=items, computed_at=now, data_quality=self.quality(board))

    def rule_intent(self, question: str) -> tuple[str | None, float]:
        """关键词打分：命中越多越可信，同分按 INTENT_KEYWORDS 声明顺序取先者。"""
        scored = {intent: sum(1 for word in words if word in question) for intent, words in INTENT_KEYWORDS.items()}
        best = max(scored, key=lambda intent: scored[intent])  # dict 保序：同分天然保留先声明者
        return (best, min(0.95, 0.6 + 0.1 * scored[best])) if scored[best] else (None, 0.0)

    async def classify(self, question: str) -> tuple[str | None, float]:
        """规则优先；规则无命中才问模型（8s 超时），意图不在白名单就直接判不支持。"""
        intent, confidence = self.rule_intent(question)
        if intent is not None:
            return intent, confidence
        if self.llm is None:
            return None, 0.0
        try:
            result = await self.llm.complete(purpose="dashboard_query",
                                             messages=[{"role": "user", "content": f"问题：{question}"}],
                                             timeout_s=LLM_TIMEOUT_S, temperature=0.0)
        except Exception:  # noqa: BLE001 - 模型侧异常不能影响只读查询
            return None, 0.0
        data = result.data if isinstance(result.data, dict) else {}
        if str(data.get("intent") or "").strip() not in INTENT_WHITELIST:
            return None, 0.0
        try:
            return str(data["intent"]).strip(), max(0.0, min(1.0, float(data.get("confidence") or 0.0)))
        except (TypeError, ValueError):
            return None, 0.0

    async def query(self, text: str) -> QueryAnswerDTO:
        """自然语言入口：拒绝空问题与超长问题，不猜、不编数。"""
        question = (text or "").strip()
        if not question or len(question) > QUERY_MAX_CHARS:
            raise AppError(30001, f"q 必须是 1-{QUERY_MAX_CHARS} 字的自然语言问题", http_status=422,
                           detail={"field": "q", "max_chars": QUERY_MAX_CHARS})
        now = self.now()
        intent, confidence = await self.classify(question)
        if intent is None:
            return QueryAnswerDTO(intent=None, intent_confidence=0.0, answer=UNSUPPORTED_TEXT, unsupported=True,
                                  basis=[], sources=[], computed_at=now,
                                  data_quality=DataQuality(insufficient=True, level="low", missing=["intent_unknown"],
                                                           notes=["意图不在白名单；不猜答案"]))
        board = await self.load(now)
        checks = {"projects_overview": ("project", board.projects), "risks_top": ("risk_snapshot", board.snapshots),
                  "tasks_overdue": ("task", board.tasks), "meetings_recent": ("window_empty", board.meetings)}
        flag, data = checks[intent]
        return self.answer(intent, board, now, confidence, [] if data else [flag])

    def answer(self, intent: str, board: Board, now: datetime, confidence: float, missing: list[str]) -> QueryAnswerDTO:
        """按意图组装答案：结论必带 basis / sources / computed_at，数字只来自本轮聚合。"""
        values = self.metrics(board)
        basis = [BasisItemDTO(label=label, metric=key, value=values[key], formula=formula)
                 for key, label, formula in BASIS[intent]]
        text = TEMPLATES[intent].format(**values)
        sources: list[SourceRef] = []
        if intent == "risks_top":
            names = {project.id: project.name for project in board.projects}
            ranked = sorted(board.snapshots.values(), key=lambda snap: (-float(snap.score), str(snap.project_id)))
            sources = [SourceRef(type="risk_snapshot", id=str(snap.id), label=names.get(snap.project_id, "未知项目"))
                       for snap in ranked[:TOP_ITEMS]]
            if ranked:
                top, label = ranked[0], names.get(ranked[0].project_id, "未知项目")
                level = RISK_LEVEL_LABELS.get(top.level, top.level)
                basis.append(BasisItemDTO(label=f"{label} 风险分", metric="risk_score", value=round(float(top.score), 1),
                                          formula=f"risk.risk_snapshots.score（level={top.level}, {top.risk_type}）"))
                text = f"风险最高的是「{label}」，风险分 {float(top.score):.1f}（{level}，主因 {top.risk_type}）。"
        elif intent == "tasks_overdue":
            due = sorted([task for task in board.tasks if task.is_open and task.due_date and task.due_date < now.date()],
                         key=lambda task: (task.due_date, task.external_id))
            sources = [SourceRef(type="plane_task", id=task.external_id, label=task.title) for task in due[:TOP_ITEMS]]
            if due:
                days = (now.date() - due[0].due_date).days
                basis.append(BasisItemDTO(label=due[0].title, metric="overdue_days", value=days,
                                          formula=f"{due[0].project_code} / status={due[0].status}"))
                text = f"当前有 {len(due)} 个逾期未完成任务，最久的是「{due[0].title}」，逾期 {days} 天。"
        elif intent == "meetings_recent":
            sources = [SourceRef(type="meeting", id=str(item.id), label=item.title)
                       for item in board.meetings[:TOP_ITEMS]]
            if board.meetings:
                start = self.week_start(now).date().isoformat()
                text = f"本周（{start} 起）共 {len(board.meetings)} 场会议，最近一场是「{board.meetings[0].title}」。"
        else:
            sources = [SourceRef(type="platform_project", id=str(item.id), label=f"{item.code} {item.name}")
                       for item in board.projects]
        quality = self.quality(board)
        extra = list(quality.missing) + [item for item in missing if item not in quality.missing]
        return QueryAnswerDTO(intent=intent, intent_confidence=round(confidence, 2), answer=text, basis=basis,
                              sources=sources, computed_at=now,
                              data_quality=DataQuality(insufficient=bool(extra), level=quality.level, missing=extra,
                                                       notes=quality.notes))

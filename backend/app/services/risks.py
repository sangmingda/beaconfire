"""风险引擎服务：任务快照 → 四维评分 → 快照/预警落库（docs/22 §22.4）。

纯函数打分与编排分离；缺失维度剔除后权重归一化，分数统一用 Decimal + ROUND_HALF_UP。
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Mapping, NamedTuple, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.clock import Clock
from ..core.config import Settings
from ..core.errors import not_found
from ..models.integration import ExternalObject
from ..models.risk import RiskSnapshot
from ..repositories.core import ProjectRepository
from ..repositories.integration import ExternalObjectRepository
from ..repositories.risk import AlertRepository, RiskSnapshotRepository

TASK_OBJECT_TYPE, PROJECT_OBJECT_TYPE = "plane_task", "plane_project"
RISK_TYPES = ("schedule", "overdue", "workload", "dependency")
WEIGHTS: Mapping[str, Decimal] = {"schedule": Decimal("0.35"), "overdue": Decimal("0.30"),
                                  "workload": Decimal("0.20"), "dependency": Decimal("0.15")}
LABELS = {"schedule": "进度", "overdue": "逾期", "workload": "负载", "dependency": "依赖"}
THRESHOLDS = (("critical", Decimal("80.0")), ("high", Decimal("60.0")), ("medium", Decimal("30.0")))
DONE_STATUSES = frozenset({"done", "completed", "closed", "cancelled"})
ALERT_LEVELS = frozenset({"critical", "high"})
ZERO, HUNDRED, ONE = Decimal("0"), Decimal("100"), Decimal("0.1")
MIN_AVAILABLE_WEIGHT = Decimal("0.60")
WORKLOAD_THRESHOLD, WORKLOAD_SATURATION = 3, 6
SCHEDULE_HORIZON, OVERDUE_SATURATION = 14, 7


def round1(value: Any) -> Decimal:
    """四舍五入到 1 位小数（33.45 → 33.5），与 PG `numeric(4,1)` 对齐。"""
    return Decimal(str(value)).quantize(ONE, rounding=ROUND_HALF_UP)


def level_for(score: Decimal | float) -> str:
    """等级边界：>=30 medium、>=60 high、>=80 critical，其余 low。"""
    quantized = round1(score)
    for level, threshold in THRESHOLDS:
        if quantized >= threshold:
            return level
    return "low"


class Factor(NamedTuple):
    """单维度评分；`score is None` 表示数据不足，该维度不参与加权。"""

    risk_type: str
    score: Decimal | None = None
    factors: Mapping[str, Any] = {}
    missing: tuple[str, ...] = ()


class Outcome(NamedTuple):
    """一次重算的结果汇总（服务 → 接口的传输对象）。"""

    run_id: str
    computed: int
    skipped: int
    snapshots: list[RiskSnapshot]
    alerts_created: int
    alerts_reused: int
    data_quality: dict[str, Any]


def score_schedule(due_date: date | None, today: date) -> Factor:
    """进度风险：14 天外 0，到期当天及逾期 100，其余按剩余天数线性上升。"""
    if due_date is None:
        return Factor("schedule", None, {"formula_id": "schedule.proximity.v1"}, ("due_date",))
    left = (due_date - today).days
    raw = HUNDRED if left <= 0 else max(ZERO, (HUNDRED * (SCHEDULE_HORIZON - left)) / SCHEDULE_HORIZON)
    return Factor("schedule", round1(raw), {"formula_id": "schedule.proximity.v1", "days_left": left})


def score_overdue(due_date: date | None, today: date) -> Factor:
    """逾期风险：按逾期天数线性上升，7 天饱和到 100。"""
    if due_date is None:
        return Factor("overdue", None, {"formula_id": "overdue.elapsed.v1"}, ("due_date",))
    days_over = (today - due_date).days
    raw = ZERO if days_over <= 0 else min(HUNDRED, (HUNDRED * days_over) / OVERDUE_SATURATION)
    return Factor("overdue", round1(raw), {"formula_id": "overdue.elapsed.v1", "days_overdue": max(0, days_over)})


def score_workload(assignee: str | None, workload: Mapping[str, int]) -> Factor:
    """负载风险：同负责人未完成任务数超阈值后线性上升，6 个饱和到 100。"""
    if not assignee:
        return Factor("workload", None, {"formula_id": "workload.count.v1"}, ("assignee",))
    count = int(workload.get(assignee, 0))
    span = WORKLOAD_SATURATION - WORKLOAD_THRESHOLD
    raw = ZERO if count <= WORKLOAD_THRESHOLD else min(HUNDRED, (HUNDRED * (count - WORKLOAD_THRESHOLD)) / span)
    return Factor("workload", round1(raw), {"formula_id": "workload.count.v1", "open_tickets": count})


def score_dependency(deps: tuple[str, ...] | None, status_by_external: Mapping[str, str]) -> Factor:
    """依赖风险：未完成依赖占比；缺键表示无依赖数据，不参与加权。"""
    if deps is None:
        return Factor("dependency", None, {"formula_id": "dependency.blocked.v1"}, ("dependencies",))
    blocked = [dep for dep in deps if status_by_external.get(dep, "").lower() not in DONE_STATUSES]
    raw = ZERO if not deps else (HUNDRED * len(blocked)) / len(deps)
    facts = {"formula_id": "dependency.blocked.v1", "dependencies": len(deps), "blocked": len(blocked)}
    return Factor("dependency", round1(raw), facts)


def combine(scores: Sequence[Factor]) -> tuple[Decimal, str, str | None, Decimal, list[str]]:
    """归一化加权：返回 (复合分, 等级, 主风险, 可用权重, 缺失项)，权重不足则为 insufficient。"""
    available = [item for item in scores if item.score is not None]
    missing = sorted({name for item in scores for name in item.missing})
    weight = sum((WEIGHTS[item.risk_type] for item in available), ZERO)
    if weight < MIN_AVAILABLE_WEIGHT:
        return ZERO, "insufficient", None, weight, missing
    weighted = sum((WEIGHTS[item.risk_type] * item.score for item in available), ZERO)  # type: ignore[operator]
    composite = round1(weighted / weight)
    rank = lambda item: (WEIGHTS[item.risk_type] * item.score, -RISK_TYPES.index(item.risk_type))  # noqa: E731
    best = max(available, key=rank)
    return composite, level_for(composite), best.risk_type, weight, missing


def parse_date(value: Any) -> date | None:
    """ISO 字符串 / date / datetime → date，无法解析视为缺失。"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def parse_dependencies(raw: Mapping[str, Any]) -> tuple[str, ...] | None:
    """缺键返回 None（不可评估），有值但为空返回 ()（可评估且为 0）。"""
    value = next((raw[key] for key in ("dependencies", "depends_on", "blocked_by") if raw.get(key) is not None), None)
    if value is None:
        return None
    items = [value] if isinstance(value, str) else list(value) if isinstance(value, (list, tuple, set)) else [value]
    return tuple(text for text in (str(item).strip() for item in items) if text)


def build_task(row: ExternalObject, project_id: uuid.UUID) -> dict[str, Any]:
    """把 `integration.external_objects` 任务行展开成评分所需的扁平事实。"""
    raw = row.raw_payload or {}
    status = str(raw.get("status") or "todo").lower()
    assignee = str(raw.get("assignee") or "").strip()
    return {"external_id": str(row.external_id), "project_id": project_id, "status": status,
            "title": str(raw.get("title") or row.external_key or row.external_id), "assignee": assignee or None,
            "due_date": parse_date(raw.get("due_date")), "dependencies": parse_dependencies(raw),
            "is_done": status in DONE_STATUSES}


def quality_of(missing: Sequence[str]) -> dict[str, Any]:
    """data_quality：有缺项即降级为 medium，并说明权重已归一化。"""
    if not missing:
        return {"level": "high", "missing": [], "notes": []}
    return {"level": "medium", "missing": list(missing), "notes": ["数据不足维度已剔除，权重按可用维度归一化"]}


async def recompute(session: AsyncSession, workspace_id: uuid.UUID, settings: Settings,
                    clock: Clock, *, project_id: uuid.UUID | None = None) -> Outcome:
    """重算目标项目全部未完成任务的风险，落快照并按去重键生成 high/critical 预警。"""
    now = clock.now()
    today = now.date()
    projects_repo = ProjectRepository(session, workspace_id)
    if project_id is None:
        projects = sorted(await projects_repo.list_all(), key=lambda item: item.code)
    else:
        project = await projects_repo.get(project_id)
        if project is None:
            raise not_found("项目不存在")
        projects = [project]
    id_by_code = {item.code: item.id for item in projects}
    code_by_id = {item.id: item.code for item in projects}
    name_by_id = {item.id: item.name for item in projects}

    objects = ExternalObjectRepository(session, workspace_id)
    project_by_external: dict[str, uuid.UUID] = {}
    for row in await objects.list_by_type(PROJECT_OBJECT_TYPE):
        raw = row.raw_payload or {}
        target = id_by_code.get(str(raw.get("identifier") or ""))
        if target is None and row.internal_id in code_by_id:
            target = row.internal_id
        if target is not None and row.external_id:
            project_by_external[str(row.external_id)] = target

    tasks: list[dict[str, Any]] = []
    for row in await objects.list_by_type(TASK_OBJECT_TYPE):
        raw = row.raw_payload or {}
        external = str(raw.get("project_external_id") or "")
        target = id_by_code.get(str(raw.get("project_code") or "")) or project_by_external.get(external)
        if target is not None:
            tasks.append(build_task(row, target))
    status_by_external = {task["external_id"]: task["status"] for task in tasks}
    workload: dict[uuid.UUID, dict[str, int]] = {}
    for task in tasks:
        if not task["is_done"] and task["assignee"]:
            bucket = workload.setdefault(task["project_id"], {})
            bucket[task["assignee"]] = bucket.get(task["assignee"], 0) + 1

    version = settings.algorithm_version
    weights = {name: float(value) for name, value in WEIGHTS.items()}
    snapshots_repo = RiskSnapshotRepository(session, workspace_id)
    written: list[RiskSnapshot] = []
    missing_all: set[str] = set()
    skipped = 0
    for task in tasks:
        if task["is_done"]:
            skipped += 1
            continue
        scores = [
            score_schedule(task["due_date"], today),
            score_overdue(task["due_date"], today),
            score_workload(task["assignee"], workload.get(task["project_id"], {})),
            score_dependency(task["dependencies"], status_by_external),
        ]
        composite, level, primary, weight, missing = combine(scores)
        if level == "insufficient":
            skipped += 1
            continue
        missing_all.update(missing)
        quality = quality_of(missing)
        for item in scores:
            if item.score is None:
                continue
            factors = {**item.factors, "primary_risk_type": primary, "composite_score": float(composite),
                       "available_weight": float(weight), "weights": weights, "data_quality": quality,
                       "missing_dimensions": missing}
            sources = [{"type": TASK_OBJECT_TYPE, "id": task["external_id"], "label": task["title"][:120]}]
            row = RiskSnapshot(project_id=task["project_id"], task_external_id=task["external_id"],
                               risk_type=item.risk_type, score=item.score, level=level_for(item.score),
                               algorithm_version=version, factors=factors, sources=sources, computed_at=now)
            written.append(await snapshots_repo.insert(row))

    best: dict[tuple[uuid.UUID, str], RiskSnapshot] = {}
    for row in written:
        if row.level in ALERT_LEVELS and row.project_id is not None:
            key = (row.project_id, row.risk_type)
            if key not in best or row.score > best[key].score:
                best[key] = row

    alerts = AlertRepository(session, workspace_id)
    created = reused = 0
    for (pid, risk_type), row in sorted(best.items()):
        dedup_key = f"{code_by_id.get(pid, str(pid))}:{risk_type}:{today.isoformat()}"
        title = f"{name_by_id.get(pid, '项目')} · {LABELS.get(risk_type, risk_type)}风险"
        detail = f"评分 {float(row.score)}，等级 {row.level.capitalize()}；触发任务 {row.task_external_id}。"
        if await alerts.upsert_by_dedup_key(row, dedup_key=dedup_key, title=title, detail=detail):
            created += 1
        else:
            reused += 1

    if written:
        quality = quality_of(sorted(missing_all))
    else:
        quality = {"level": "low", "missing": ["tasks"], "notes": ["没有可评估的任务快照"]}
    return Outcome(run_id=f"run-{uuid.uuid4().hex[:12]}", computed=len(written), skipped=skipped,
                   snapshots=written, alerts_created=created, alerts_reused=reused, data_quality=quality)

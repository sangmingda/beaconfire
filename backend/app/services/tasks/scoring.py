"""评分与工期估算（docs/21 §21.4.2—§21.4.7、§21.4.10）。

纯函数，不碰 I/O：所有「现在几点」「今天几号」都由调用方从 `Clock` 取好传进来，
保证同一输入 + 同一 Clock + 同一配置得到逐字段相同的结果。
"""
from __future__ import annotations

import math
from datetime import date, timedelta

from ...core.errors import effort_invalid, insufficient_data, productivity_invalid
from ...schemas.tasks import (
    DurationEstimate,
    DurationSource,
    OwnerSuggestion,
    Priority,
    PriorityBreakdown,
)
from .text import MODULES, normalize

BI_TIER1 = ("收入", "付费", "合规", "安全", "核心链路", "上线", "客户", "事故", "资损")
BI_TIER2 = ("体验", "效率", "报表", "通知", "导出", "重构", "优化", "文档")

BONUS_STRONG = ("今天", "立刻", "马上", "紧急", "尽快")
BONUS_WEAK = ("本周", "下周", "这个版本", "下个版本", "本季度")

PRIORITY_ALGORITHM = "priority-score/v1"
DURATION_ALGORITHM = "duration/v1"

PRIORITY_P0 = 80.0
PRIORITY_P1 = 60.0
PRIORITY_P2 = 40.0

RISK_WINDOW_DAYS = 90
RISK_MIN_SAMPLE = 5
RECENT_SIMILAR_DAYS = 30

OWNER_WEIGHTS = (0.5, 0.3, 0.2)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def round1(value: float) -> float:
    return round(float(value), 1)


def round6(value: float) -> float:
    return round(float(value), 6)


def score_business_impact(text: str) -> tuple[float, list[str]]:
    """§21.4.2：关键词加权 + 模块覆盖，10 分打底。"""
    normalized = normalize(text)
    tier1 = [word for word in BI_TIER1 if word in normalized]
    tier2 = [word for word in BI_TIER2 if word in normalized]
    n1 = min(2, len(tier1))
    n2 = min(2, len(tier2))
    modules = [module for module in MODULES if module in normalized]
    keyword_score = min(60, 30 * n1 + 15 * n2)
    module_score = min(30, 10 * len(modules))
    score = clamp(round1(10 + keyword_score + module_score), 0.0, 100.0)
    reasons: list[str] = []
    if tier1:
        reasons.append(f"高影响关键词：{'、'.join(tier1[:2])}")
    if tier2:
        reasons.append(f"效率类关键词：{'、'.join(tier2[:2])}")
    if modules:
        reasons.append(f"覆盖模块：{'、'.join(modules)}")
    return score, reasons


def score_urgency(
    *, planned_finish: date | None, today: date, text: str
) -> tuple[float, list[str]]:
    """§21.4.3：剩余天数分档 + 明确性词加成。"""
    normalized = normalize(text)
    bonus = 0.0
    reasons: list[str] = []
    if any(word in normalized for word in BONUS_STRONG):
        bonus = 20.0
        reasons.append("文本含强时效词")
    elif any(word in normalized for word in BONUS_WEAK):
        bonus = 10.0
        reasons.append("文本含弱时效词")
    if planned_finish is None:
        base = 40.0
        reasons.append("缺少计划完成时间，按中位 40 分处理")
    else:
        days = (planned_finish - today).days
        if days < 0:
            base = 100.0
        elif days <= 1:
            base = 95.0
        elif days <= 3:
            base = 85.0
        elif days <= 7:
            base = 70.0
        elif days <= 14:
            base = 55.0
        elif days <= 30:
            base = 35.0
        else:
            base = 20.0
        reasons.append(f"剩余 {days} 天，紧急度基准 {base:.0f} 分")
    return clamp(round1(base + bonus), 0.0, 100.0), reasons


def score_dependency(edge_count: int) -> tuple[float, list[str]]:
    """§21.4.4：未完成依赖条数分档。"""
    if edge_count <= 0:
        score = 0.0
    elif edge_count <= 2:
        score = 30.0
    elif edge_count <= 5:
        score = 60.0
    elif edge_count <= 10:
        score = 80.0
    else:
        score = 100.0
    return score, [f"未完成依赖 {edge_count} 条"] if edge_count else []


def score_risk(*, delayed: int, closed: int) -> tuple[float, bool, list[str]]:
    """§21.4.5：近 90 天同项目延期率；样本不足固定 50 分并标降级。"""
    if closed < RISK_MIN_SAMPLE:
        return 50.0, True, [f"近 {RISK_WINDOW_DAYS} 天关闭任务仅 {closed} 条，样本不足按 50 分处理"]
    ratio = delayed / closed
    score = clamp(round1(100 * min(1.0, ratio * 1.25)), 0.0, 100.0)
    return score, False, [f"近 {RISK_WINDOW_DAYS} 天延期率 {ratio:.2%}"]


def synthesize(
    *, business_impact: float, urgency: float, dependency: float, risk: float,
    weights: dict[str, float],
) -> tuple[float, dict[str, float]]:
    """§21.4.6：加权求和，权重和必须为 1（构造配置时已校验）。"""
    weighted = {
        "bi": round6(business_impact * float(weights["bi"])),
        "ug": round6(urgency * float(weights["ug"])),
        "dp": round6(dependency * float(weights["dp"])),
        "rk": round6(risk * float(weights["rk"])),
    }
    score = round1(sum(weighted.values()))
    return score, weighted


def priority_of(score: float) -> Priority:
    if score >= PRIORITY_P0:
        return Priority.P0
    if score >= PRIORITY_P1:
        return Priority.P1
    if score >= PRIORITY_P2:
        return Priority.P2
    return Priority.P3


def build_breakdown(
    *,
    text: str,
    planned_finish: date | None,
    today: date,
    dependency_edges: int,
    delayed: int,
    closed: int,
    weights: dict[str, float],
) -> tuple[PriorityBreakdown, bool]:
    bi, bi_reasons = score_business_impact(text)
    ug, ug_reasons = score_urgency(planned_finish=planned_finish, today=today, text=text)
    dp, dp_reasons = score_dependency(dependency_edges)
    rk, risk_degraded, rk_reasons = score_risk(delayed=delayed, closed=closed)
    score, weighted = synthesize(
        business_impact=bi, urgency=ug, dependency=dp, risk=rk, weights=weights
    )
    breakdown = PriorityBreakdown(
        business_impact_raw=bi,
        urgency_raw=ug,
        dependency_raw=dp,
        risk_raw=rk,
        weights={key: round6(float(weights[key])) for key in ("bi", "ug", "dp", "rk")},
        weighted=weighted,
        score=score,
        priority=priority_of(score),
        reasons=bi_reasons + ug_reasons + dp_reasons + rk_reasons,
        algorithm_version=PRIORITY_ALGORITHM,
    )
    return breakdown, risk_degraded


def resolve_effort(
    *, remaining_effort: float | None, subtask_estimates: list[float]
) -> tuple[float, DurationSource]:
    """§21.4.7：显式人日优先，其次用子任务估时求和；都没有则 10007。"""
    if remaining_effort is not None:
        if remaining_effort <= 0 or remaining_effort > 1000:
            raise effort_invalid(
                f"remaining_effort 必须在 (0, 1000] 之间，当前为 {remaining_effort}",
                remaining_effort=remaining_effort,
            )
        return float(remaining_effort), DurationSource.EXPLICIT
    total = round(sum(float(item) for item in subtask_estimates), 2)
    if total <= 0:
        raise insufficient_data(
            "缺少剩余工作量：既未提供 remaining_effort，子任务估时之和也为 0",
            missing=["remaining_effort"],
        )
    return total, DurationSource.DERIVED_FROM_SUBTASKS


def estimate_duration(
    *,
    remaining_effort: float | None,
    subtask_estimates: list[float],
    productivity: float | None,
    productivity_fallback: str,
    productivity_default: float,
    epsilon: float,
    cap_days: float,
    today: date,
    planned_finish: date | None,
) -> DurationEstimate:
    """§21.4.7 的单次估算；缺计划完成时间不阻断，只记 `no_planned_finish`。"""
    effort, source = resolve_effort(
        remaining_effort=remaining_effort, subtask_estimates=subtask_estimates
    )
    notes: list[str] = []
    degraded = False
    current = productivity if productivity is not None else 0.0
    if current <= epsilon:
        if productivity_fallback == "strict":
            raise productivity_invalid(productivity=current)
        current = productivity_default
        degraded = True
        notes.append("productivity_fallback")
    predicted_days = round1(effort / max(current, epsilon))
    if predicted_days > cap_days:
        predicted_days = round1(cap_days)
        notes.append("duration_capped")
    predicted_finish = today + timedelta(days=math.ceil(predicted_days))
    if planned_finish is None:
        delay_days = 0.0
        notes.append("no_planned_finish")
    else:
        delay_days = round1(max(0.0, float((predicted_finish - planned_finish).days)))
    return DurationEstimate(
        remaining_effort=round1(effort),
        productivity=round1(current),
        predicted_remaining_days=predicted_days,
        predicted_finish=predicted_finish,
        planned_finish=planned_finish,
        delay_days=delay_days,
        source=source,
        degraded=degraded,
        algorithm_version=DURATION_ALGORITHM,
        notes=notes,
    )


def owner_suggestions(
    *,
    candidates: list[dict[str, object]],
    module_tags: set[str],
    required_tags: set[str],
    load_cap: int,
) -> list[OwnerSuggestion]:
    """§21.4.10：技能 0.5 + 负载 0.3 + 近期相似 0.2；全零技能仍入榜但标低置信。"""
    wanted = set(module_tags) | set(required_tags)
    scored: list[OwnerSuggestion] = []
    for item in candidates:
        user_id = item["user_id"]
        display_name = str(item.get("display_name") or "")
        skills = set(item.get("skill_tags") or ())
        open_tasks = int(item.get("open_tasks") or 0)
        recent_similar = int(item.get("recent_similar") or 0)
        skill_hit = 1.0 if skills & wanted else 0.0
        load_score = clamp(1 - open_tasks / load_cap, 0.0, 1.0)
        recent_score = min(1.0, recent_similar / 3.0)
        score = round1(
            100
            * (
                OWNER_WEIGHTS[0] * skill_hit
                + OWNER_WEIGHTS[1] * load_score
                + OWNER_WEIGHTS[2] * recent_score
            )
        )
        reasons: list[str] = []
        if skill_hit:
            reasons.append(f"技能命中：{'、'.join(sorted(skills & wanted))}")
        reasons.append(f"进行中任务 {open_tasks} 个")
        if recent_similar:
            reasons.append(f"近 {RECENT_SIMILAR_DAYS} 天完成相似任务 {recent_similar} 个")
        scored.append(
            OwnerSuggestion(
                user_id=user_id,
                display_name=display_name,
                score=score,
                skill_hit=bool(skill_hit),
                open_tasks=open_tasks,
                recent_similar=recent_similar,
                low_confidence=skill_hit == 0.0,
                reasons=reasons,
            )
        )
    scored.sort(key=lambda item: (-item.score, item.open_tasks, str(item.user_id)))
    return scored


__all__ = [
    "build_breakdown",
    "clamp",
    "estimate_duration",
    "owner_suggestions",
    "priority_of",
    "resolve_effort",
    "round1",
    "round6",
    "score_business_impact",
    "score_dependency",
    "score_risk",
    "score_urgency",
    "synthesize",
]

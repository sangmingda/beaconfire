"""拆条与依赖识别（docs/21 §21.4.8、§21.4.9）。

规则路径与 LLM 路径产出同一种 `SubtaskDraft`，最后都过同一套校验：
`seq` 必连续、`display_key` 由服务端生成、估时为 0.5 的倍数且 0 < x <= 5.0。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ...adapters.protocols import PlaneTask
from ...schemas.tasks import DependencyEdge, DependencyType, Priority, SubtaskDraft, SubtaskStatus
from .text import (
    channel_of,
    first_verb,
    has_channel_action,
    matched_modules,
    normalize,
    similarity,
    split_clauses,
    truncate,
)

CHANNEL_PAIR_TITLES = ("通知渠道抽象层", "通知接入")
CHANNEL_ABSTRACT_ESTIMATE = 1.5
CHANNEL_ACCESS_ESTIMATE = 1.0
FALLBACK_ESTIMATE = 0.5
TITLE_LIMIT = 30
DELIVERABLE_LIMIT = 20
MERGE_SIMILARITY = 0.85
ESTIMATE_CAP = 5.0
HEAVY_WORDS = ("接入", "联调", "迁移")
DE_LEGACY_WORDS = ("文档", "测试", "优化")

EXPLICIT_MARKERS = ("依赖", "前置", "基于", "先做", "依赖关系", "之前完成")
DEPENDENCY_LIMIT = 3

_PRIORITY_ORDER = (Priority.P0, Priority.P1, Priority.P2, Priority.P3)
_DROP_RANK = dict(zip(_PRIORITY_ORDER, _PRIORITY_ORDER[1:] + _PRIORITY_ORDER[-1:]))


@dataclass(slots=True)
class BreakdownResult:
    subtasks: list[SubtaskDraft] = field(default_factory=list)
    unsplittable: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    degraded: bool = False


def _deliverable(clause: str, verb_pos: int, verb: str) -> str:
    tail = clause[verb_pos + len(verb) :]
    for word in ("的", "了", "和", "与", "及", "等"):
        tail = tail.replace(word, "")
    tail = tail.strip()
    if not tail:
        tail = clause
    return truncate(tail, DELIVERABLE_LIMIT)


def _estimate(clause: str, secondary_modules: list[str]) -> float:
    value = 0.5 * (1 + min(2, len(secondary_modules)))
    if any(word in clause for word in HEAVY_WORDS):
        value += 0.5
    return min(ESTIMATE_CAP, value)


def _drop_priority(priority: Priority, clause: str) -> Priority:
    if any(word in clause for word in DE_LEGACY_WORDS):
        return _DROP_RANK[priority]
    return priority


def _make_subtask(
    *, clause: str, verb_pos: int, verb: str, modules: list[str], priority: Priority
) -> SubtaskDraft:
    primary = modules[0] if modules else ""
    secondary = modules[1:]
    deliverable = _deliverable(clause, verb_pos, verb)
    if primary:
        title = f"{primary}{deliverable}"
    else:
        # 没有模块词时保留动词，否则「告警聚合」会被削成「聚合」。
        title = f"{verb}{deliverable}"
    return SubtaskDraft(
        seq=0,
        display_key="",
        title=truncate(title, TITLE_LIMIT),
        acceptance_criteria=(
            f"{verb}{primary}完成，{deliverable}可通过验收；异常输入返回明确错误。"
        ),
        estimate_days=_estimate(clause, secondary),
        priority=_drop_priority(priority, clause),
        status=SubtaskStatus.PROPOSED,
    )


def _channel_pair(clause: str, priority: Priority) -> list[SubtaskDraft] | None:
    channel = channel_of(clause)
    if channel is None or not has_channel_action(clause):
        return None
    abstract_title, access_suffix = CHANNEL_PAIR_TITLES
    return [
        SubtaskDraft(
            seq=0,
            display_key="",
            title=abstract_title,
            acceptance_criteria=(
                f"通知通道抽象完成，{access_suffix}可替换通道；异常输入返回明确错误。"
            ),
            estimate_days=CHANNEL_ABSTRACT_ESTIMATE,
            priority=priority,
            status=SubtaskStatus.PROPOSED,
        ),
        SubtaskDraft(
            seq=0,
            display_key="",
            title=truncate(f"{channel}{access_suffix}", TITLE_LIMIT),
            acceptance_criteria=(
                f"接入{channel}完成，{access_suffix}可发送；异常输入返回明确错误。"
            ),
            estimate_days=CHANNEL_ACCESS_ESTIMATE,
            priority=priority,
            status=SubtaskStatus.PROPOSED,
        ),
    ]


def _finalize(
    items: list[SubtaskDraft], *, unsplittable: list[str], notes: list[str], degraded: bool,
    subtask_max: int,
) -> BreakdownResult:
    kept: list[SubtaskDraft] = []
    for item in items:
        if any(similarity(item.title, other.title) >= MERGE_SIMILARITY for other in kept):
            continue
        kept.append(item)
    if len(kept) > subtask_max:
        kept = kept[:subtask_max]
        notes.append("subtasks_truncated")
    for index, item in enumerate(kept, start=1):
        item.seq = index
        item.display_key = f"T-{100 + index}"
    return BreakdownResult(
        subtasks=kept, unsplittable=unsplittable, notes=notes, degraded=degraded
    )


def rule_breakdown(
    raw_text: str, *, parent_priority: Priority, subtask_max: int
) -> BreakdownResult:
    """§21.4.8 规则拆条：先处理普通子句，再补通知通道成对条目。"""
    notes: list[str] = []
    unsplittable: list[str] = []
    plain: list[SubtaskDraft] = []
    channels: list[SubtaskDraft] = []

    for clause in split_clauses(raw_text):
        pair = _channel_pair(clause, parent_priority)
        if pair is not None:
            channels.extend(pair)
            continue
        hit = first_verb(clause)
        if hit is None:
            unsplittable.append(clause)
            continue
        modules = matched_modules(clause)
        plain.append(
            _make_subtask(
                clause=clause,
                verb_pos=hit[0],
                verb=hit[1],
                modules=modules,
                priority=parent_priority,
            )
        )

    items = plain + channels
    if not items:
        degraded = True
        notes.append("no_verb_fallback")
        fallback = SubtaskDraft(
            seq=1,
            display_key="T-101",
            title=truncate(normalize(raw_text), TITLE_LIMIT),
            acceptance_criteria="整体交付可通过验收；异常输入返回明确错误。",
            estimate_days=FALLBACK_ESTIMATE,
            priority=parent_priority,
            status=SubtaskStatus.PROPOSED,
        )
        return BreakdownResult(
            subtasks=[fallback], unsplittable=unsplittable, notes=notes, degraded=True
        )

    return _finalize(
        items,
        unsplittable=unsplittable,
        notes=notes,
        degraded=False,
        subtask_max=subtask_max,
    )


def validate_llm_subtasks(
    payload: object, *, subtask_max: int
) -> BreakdownResult | None:
    """把 LLM 返回的 dict 校验成 `list[SubtaskDraft]`；不合法返回 None 由调用方降级。"""
    if not isinstance(payload, dict):
        return None
    raw_items = payload.get("subtasks")
    if not isinstance(raw_items, list) or not raw_items:
        return None
    items: list[SubtaskDraft] = []
    try:
        for raw in raw_items:
            if not isinstance(raw, dict):
                return None
            item = SubtaskDraft.model_validate({**raw, "seq": 0, "display_key": ""})
            if item.estimate_days <= 0 or item.estimate_days > ESTIMATE_CAP:
                return None
            if abs(item.estimate_days * 2 - round(item.estimate_days * 2)) > 1e-9:
                return None
            items.append(item)
    except Exception:  # noqa: BLE001 — 任何校验失败都走规则降级
        return None
    return _finalize(
        items, unsplittable=[], notes=[], degraded=False, subtask_max=subtask_max
    )


def detect_dependencies(
    *,
    raw_text: str,
    subtasks: list[SubtaskDraft],
    candidates: list[PlaneTask],
    threshold: float,
) -> list[DependencyEdge]:
    """§21.4.9：显式关键词给 EXPLICIT，字面相似度给 SIMILAR；同目标只留最高分。"""
    normalized = normalize(raw_text)
    explicit_hits = [word for word in EXPLICIT_MARKERS if word in normalized]
    best: dict[str, DependencyEdge] = {}
    for subtask in subtasks:
        for candidate in candidates:
            if not candidate.external_id:
                continue
            score = similarity(subtask.title, candidate.title)
            if score >= threshold:
                edge_type = DependencyType.EXPLICIT if explicit_hits else DependencyType.SIMILAR
                confidence = 1.0 if explicit_hits else round(score, 6)
                terms = list(explicit_hits) if explicit_hits else _shared_terms(
                    subtask.title, candidate.title
                )
            elif explicit_hits and any(word in normalize(candidate.title) for word in explicit_hits):
                edge_type = DependencyType.EXPLICIT
                confidence = 1.0
                terms = list(explicit_hits)
            else:
                continue
            edge = DependencyEdge(
                from_seq=subtask.seq,
                to_task_id=candidate.external_id,
                type=edge_type,
                confidence=confidence,
                matched_terms=terms,
            )
            current = best.get(candidate.external_id)
            if current is None or _edge_rank(edge) > _edge_rank(current):
                best[candidate.external_id] = edge
    ordered = sorted(best.values(), key=_edge_sort_key)
    return ordered[:DEPENDENCY_LIMIT]


def _shared_terms(left: str, right: str) -> list[str]:
    from .text import grams

    shared = grams(left) & grams(right)
    return sorted(shared)[:3]


def _type_rank(edge: DependencyEdge) -> int:
    return {
        DependencyType.EXPLICIT: 0,
        DependencyType.MANUAL: 1,
        DependencyType.SIMILAR: 2,
    }[edge.type]


def _edge_rank(edge: DependencyEdge) -> tuple[int, float]:
    return (-_type_rank(edge), edge.confidence)


def _edge_sort_key(edge: DependencyEdge) -> tuple[int, float, str]:
    return (_type_rank(edge), -edge.confidence, edge.to_task_id or "")


__all__ = [
    "BreakdownResult",
    "DependencyType",
    "detect_dependencies",
    "rule_breakdown",
    "validate_llm_subtasks",
]

"""会议纪要抽取引擎：LLM 结构化 + 确定性规则兜底（docs/23 §23.4）。

本模块只做「原文 → 摘要/待办/决策」的转换与一次 LLM 调用，不碰数据库、不依赖
workspace：调用异常、返回不可解析、或模型抽不出条目时自动降级为规则抽取。
切句、责任人、截止日期全部复用 `schemas.collab` 的纯函数，不使用随机数与哈希
排序，因此同一份原文两次抽取必得同一结构。
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, NamedTuple

from ..adapters.protocols import LLMProvider
from ..schemas.collab import (
    ACTION_HINTS,
    DECISION_HINTS,
    MINUTES_JSON_SCHEMA,
    owner_hint,
    parse_due,
    split_clauses,
)

#: 模型输出的待办字段别名（规则适配器会回 assignee_hint / due_hint）
_TITLE_KEYS: tuple[str, ...] = ("title", "content")
_OWNER_KEYS: tuple[str, ...] = ("owner", "owner_hint", "assignee_hint", "owner_email")
_DUE_KEYS: tuple[str, ...] = ("due_date", "due_hint")
EMPTY_REASON = "未从会议记录中识别出待办或决策，请补充明确的行动项"
_TOPPED_UP = "模型未抽取到条目，已补充规则抽取"

#: 待办与决策的中间结构：(title, owner_hint, due_date) / (statement,)
ActionRows = list[dict[str, Any]]


class Minutes(NamedTuple):
    """一次抽取的结果：摘要、待办、决策、是否降级、降级原因。"""

    summary: str
    actions: ActionRows
    decisions: ActionRows
    degraded: bool = False
    reason: str | None = None


def _first(raw: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """按顺序取第一个非空字段值。"""
    return next((raw[key] for key in keys if raw.get(key)), None)


def _loads(text: str | None) -> Any:
    """宽松解析模型输出：剥掉 ```json 围栏后再做 JSON 解析。"""
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", raw)
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def rule_extract(transcript: str, today: date, known: tuple[str, ...]) -> Minutes:
    """确定性规则抽取：同一原文 + 同一 today 必得同一结果。"""
    clauses = split_clauses(transcript)
    actions: ActionRows = []
    decisions: ActionRows = []
    for clause in clauses:
        if any(hint in clause for hint in DECISION_HINTS):
            decisions.append({"statement": clause[:400]})
            continue
        due_date = parse_due(clause, today)
        if due_date is not None or any(hint in clause for hint in ACTION_HINTS):
            actions.append(
                {"title": clause[:200], "owner_hint": owner_hint(clause, known), "due_date": due_date}
            )
    summary = clauses[0][:200] if clauses else ""
    if summary and len(clauses) > 1:
        summary = f"{summary}（共 {len(clauses)} 段记录）"
    return Minutes(summary, actions, decisions)


def normalize(payload: dict[str, Any], today: date, known: tuple[str, ...]) -> Minutes:
    """把模型返回的松散结构规整成统一的待办/决策字段。"""
    actions: ActionRows = []
    for raw in payload.get("action_items") or []:
        title = str(_first(raw, _TITLE_KEYS) or "").strip() if isinstance(raw, dict) else ""
        if not title:
            continue
        owner = _first(raw, _OWNER_KEYS)
        hint = str(owner).strip() if owner else None
        due = _first(raw, _DUE_KEYS)
        due_date = due if isinstance(due, date) else (parse_due(str(due), today) if due else None)
        actions.append(
            {"title": title[:200], "owner_hint": hint or owner_hint(title, known), "due_date": due_date}
        )
    decisions: ActionRows = []
    for raw in payload.get("decisions") or []:
        statement = raw.get("statement") if isinstance(raw, dict) else raw
        if text := str(statement or "").strip():
            decisions.append({"statement": text[:400]})
    return Minutes(str(payload.get("summary") or "").strip()[:500], actions, decisions)


async def _ask(llm: LLMProvider, transcript: str) -> tuple[dict[str, Any] | None, bool, str | None]:
    """调用 LLM 抽取；失败一律降级，返回 (数据, 是否降级, 原因)。"""
    messages = [
        {"role": "system", "content": "你是会议纪要助手，只能依据会议记录抽取待办与决策，不得编造。"},
        {"role": "user", "content": f"会议记录：\n{transcript[:6000]}"},
    ]
    try:
        result = await llm.complete(
            purpose="meeting_minutes",
            messages=messages,
            json_schema=MINUTES_JSON_SCHEMA,
            timeout_s=30.0,
            temperature=0.2,
        )
    except Exception as exc:  # noqa: BLE001 - 外部依赖失败必须降级而非 500
        return None, True, f"模型调用失败，已降级为规则抽取（{type(exc).__name__}）"
    data = result.data if isinstance(result.data, dict) else _loads(result.text)
    if not isinstance(data, dict):
        return None, True, "模型返回不可解析，已降级为规则抽取"
    return data, bool(result.degraded), None


async def extract_minutes(
    llm: LLMProvider, transcript: str, today: date, known: tuple[str, ...]
) -> Minutes:
    """LLM 优先、规则兜底的完整抽取链，任何环节失败都不抛异常。"""
    data, degraded, reason = await _ask(llm, transcript)
    if data is None:
        return rule_extract(transcript, today, known)._replace(degraded=True, reason=reason)
    minutes = normalize(data, today, known)
    if minutes.actions or minutes.decisions:
        return minutes._replace(degraded=degraded, reason=reason)
    fallback = rule_extract(transcript, today, known)
    if fallback.actions or fallback.decisions:
        return fallback._replace(degraded=True, reason=reason or _TOPPED_UP)
    return minutes._replace(degraded=degraded, reason=reason or EMPTY_REASON)

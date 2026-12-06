"""文本预处理（docs/21 §21.4.1）。

归一化只做四件事：全角转半角、去首尾空白、ASCII 转小写、去掉 ASCII 标点。
中文标点**保留**，因为它们是分句依据。
"""
from __future__ import annotations

import re

CLAUSE_SEPARATORS = "，,。；;、\n"
MIN_CLAUSE_LEN = 4

VERBS: tuple[str, ...] = (
    "实现",
    "新增",
    "设计",
    "接入",
    "修复",
    "重构",
    "优化",
    "补齐",
    "迁移",
    "验证",
    "支持",
    "拆分",
    "联调",
    "上线",
    "补充",
    "抽象",
    "落地",
    "打通",
    "兼容",
    "告警",
    "聚合",
    "通知",
    "推送",
    "导出",
)

MODULES: tuple[str, ...] = (
    "登录鉴权",
    "权限",
    "任务",
    "风险",
    "通知",
    "报表导出",
    "记忆",
    "协同",
)

CHANNELS: tuple[str, ...] = ("微信", "企业微信", "钉钉", "邮件", "短信", "Webhook")
CHANNEL_VERBS: tuple[str, ...] = ("通知", "推送", "接入", "告警")

ASCII_PUNCT = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")

_FULLWIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
_FULLWIDTH[0x3000] = 0x20


def normalize(text: str, *, keep_separators: bool = False) -> str:
    """全角转半角 → strip → ASCII 小写 → 去 ASCII 标点。

    `keep_separators=True` 时保留分句标点。这是必须的：全角「，」「；」会被
    全角转半角折叠成 ASCII「,」「;」，若此时一律删掉，后面 `split_clauses()`
    就再也切不开句子，整段文本会被当成一个子句（§21.4.1 要求按「，,。；;、换行」分句）。
    """
    folded = (text or "").translate(_FULLWIDTH)
    folded = folded.strip().lower()
    if keep_separators:
        return "".join(
            ch for ch in folded if ch not in ASCII_PUNCT or ch in CLAUSE_SEPARATORS
        )
    return "".join(ch for ch in folded if ch not in ASCII_PUNCT)


def split_clauses(text: str) -> list[str]:
    """按中英文标点分句，丢弃长度 <4 的碎句，保持原顺序。"""
    normalized = normalize(text, keep_separators=True)
    clauses: list[str] = []
    buffer: list[str] = []
    for ch in normalized:
        if ch in CLAUSE_SEPARATORS:
            clause = "".join(buffer).strip()
            if len(clause) >= MIN_CLAUSE_LEN:
                clauses.append(clause)
            buffer = []
        else:
            buffer.append(ch)
    tail = "".join(buffer).strip()
    if len(tail) >= MIN_CLAUSE_LEN:
        clauses.append(tail)
    return clauses


def grams(text: str) -> set[str]:
    """二元字组集合（§21.4.9 的 Jaccard 相似度基础）。"""
    cleaned = normalize(text).replace(" ", "")
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def similarity(left: str, right: str) -> float:
    """`|grams(a) ∩ grams(b)| / |grams(a) ∪ grams(b)|`，任一为空返回 0.0。"""
    lhs, rhs = grams(left), grams(right)
    if not lhs or not rhs:
        return 0.0
    return len(lhs & rhs) / len(lhs | rhs)


def first_verb(clause: str) -> tuple[int, str] | None:
    """最早出现的动词；同位取词表顺序靠前者。"""
    best: tuple[int, str] | None = None
    for verb in VERBS:
        index = clause.find(verb)
        if index < 0:
            continue
        if best is None or index < best[0]:
            best = (index, verb)
    return best


def matched_modules(clause: str) -> list[str]:
    """按 MODULES 表顺序返回命中的模块（顺序即主次）。"""
    return [module for module in MODULES if module in clause]


def channel_of(clause: str) -> str | None:
    """命中的通知通道；同时命中多个时取最长匹配（`企业微信` 不应被算成 `微信`），
    长度相同才按 CHANNELS 表顺序取第一个。"""
    hits = [channel for channel in CHANNELS if channel.lower() in clause]
    if not hits:
        return None
    return max(hits, key=lambda channel: (len(channel), -CHANNELS.index(channel)))


def has_channel_action(clause: str) -> bool:
    return any(verb in clause for verb in CHANNEL_VERBS)


def truncate(text: str, limit: int) -> str:
    """超长截断并补省略号（标题 30 字、交付物 20 字都用它）。"""
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit] + "…"


__all__ = [
    "CHANNELS",
    "CHANNEL_VERBS",
    "CLAUSE_SEPARATORS",
    "MIN_CLAUSE_LEN",
    "MODULES",
    "VERBS",
    "channel_of",
    "first_verb",
    "grams",
    "has_channel_action",
    "matched_modules",
    "normalize",
    "similarity",
    "split_clauses",
    "truncate",
]

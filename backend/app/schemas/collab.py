"""协作域 Pydantic 模型：会议纪要、待办、决策（docs/23 §23.2）。

契约范围说明：本文件只覆盖数据库已落地的字段。docs/23 里的审核态
（`review_status`）、证据回溯（`evidence` / `evidence_offset`）、内容指纹
（`content_fingerprint`）等字段尚未建表，因此不出现在请求与响应契约中。

除数据契约外，本模块还收纳会议原文的确定性解析（纯函数、无 IO、
无随机数）：`split_clauses` / `owner_hint` / `parse_due`，供服务层的
LLM 兜底与模型输出归一化复用，保证同一份原文两次得到同一结果。
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import ConfigDict, Field, field_validator

from ..core.clock import TZ
from .common import ApiModel

MeetingStatus = Literal["draft", "transcribing", "structured", "confirmed"]
ActionItemStatus = Literal["open", "in_progress", "done", "cancelled"]
DecisionStatus = Literal["proposed", "confirmed", "superseded"]
DataQualityLevel = Literal["ok", "insufficient"]

#: 待办状态白名单，与 `collab.action_items` 的 CHECK 约束保持一致
ACTION_ITEM_STATUSES: tuple[str, ...] = ("open", "in_progress", "done", "cancelled")
#: 决策状态白名单，与 `collab.decisions` 的 CHECK 约束保持一致
DECISION_STATUSES: tuple[str, ...] = ("proposed", "confirmed", "superseded")

#: 会议纪要结构化契约：只允许依据原文抽取，不提供编造空间
MINUTES_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "owner": {"type": ["string", "null"]},
                    "due_date": {"type": ["string", "null"]},
                },
                "required": ["title"],
            },
        },
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"statement": {"type": "string"}},
                "required": ["statement"],
            },
        },
    },
    "required": ["summary", "action_items", "decisions"],
}

#: 决策线索词：命中即视为结论句
DECISION_HINTS: tuple[str, ...] = ("决定", "结论", "拍板", "通过", "采用", "确定", "一致同意", "定了")
#: 待办线索词：命中即视为可执行事项
ACTION_HINTS: tuple[str, ...] = (
    "待办", "负责", "跟进", "落实", "完成", "补齐", "补充", "增加", "推进", "输出", "提交", "排期", "认领",
)
_BULLET = re.compile(r"^\s*(?:[-*•·>]+|\d+[.、)）]|\(\d+\)|（\d+）|\[\s?[xX]?\s?\])\s*")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_OWNER_TAIL = re.compile(r"([\u4e00-\u9fa5]{2,4})\s*(?:负责|跟进|落实|认领|牵头)")
_ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_CN_DATE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]")
_WEEK_DATE = re.compile(r"(本周|下周)\s*(?:周)?\s*([一二三四五六日天])")
_WEEKDAY = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_CLAUSE_SPLIT = re.compile(r"[。；;！!？?]+")


def split_clauses(transcript: str) -> list[str]:
    """把原文切成有序条目：先按行、再按标点，去掉项目符号与空段。"""
    result: list[str] = []
    for raw in transcript.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = _BULLET.sub("", raw).strip()
        for part in _CLAUSE_SPLIT.split(line) if line else []:
            clause = part.strip(" \t,，、.")
            if clause:
                result.append(clause)
    return result


def owner_hint(clause: str, known: tuple[str, ...]) -> str | None:
    """从条目里识别责任人线索：邮箱 > "X 负责/跟进" > 已知成员显示名。"""
    if email := _EMAIL.search(clause):
        return email.group(0)
    if tail := _OWNER_TAIL.search(clause):
        return tail.group(1)
    return next((name for name in known if name and name in clause), None)


def parse_due(text: str, today: date) -> date | None:
    """从文本解析截止日期：绝对日期，或相对 today 的"本周/下周 X"。"""
    try:
        if match := _ISO_DATE.search(text):
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if match := _CN_DATE.search(text):
            return date(today.year, int(match.group(1)), int(match.group(2)))
    except ValueError:
        return None
    if match := _WEEK_DATE.search(text):
        monday = today - timedelta(days=today.weekday())
        return monday + timedelta(days=(7 if match.group(1) == "下周" else 0) + _WEEKDAY[match.group(2)])
    return None


class _ORMDTO(ApiModel):
    """响应 DTO 基类：允许从 ORM 对象构造，忽略未声明的列。"""

    model_config = ConfigDict(from_attributes=True, extra="ignore", str_strip_whitespace=True)


class ActionItemDTO(_ORMDTO):
    id: uuid.UUID
    meeting_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    title: str
    owner_id: uuid.UUID | None = None
    owner_name: str | None = None
    due_date: date | None = None
    status: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DecisionDTO(_ORMDTO):
    id: uuid.UUID
    meeting_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    statement: str
    status: str
    decided_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MeetingDTO(_ORMDTO):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    title: str
    status: str
    held_at: datetime | None = None
    summary: str | None = None
    participants: list[str] = Field(default_factory=list)
    action_item_count: int = 0
    decision_count: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MeetingDetailDTO(MeetingDTO):
    transcript: str | None = None
    action_items: list[ActionItemDTO] = Field(default_factory=list)
    decisions: list[DecisionDTO] = Field(default_factory=list)


def action_item_dto(obj: Any, owner_name: str | None = None) -> dict[str, Any]:
    """把待办 ORM 对象转成响应字典（顺带补上责任人显示名）。"""
    data = ActionItemDTO.model_validate(obj).model_dump(mode="json")
    data["owner_name"] = owner_name
    return data


def decision_dto(obj: Any) -> dict[str, Any]:
    """把决策 ORM 对象转成响应字典。"""
    return DecisionDTO.model_validate(obj).model_dump(mode="json")


def meeting_dto(obj: Any, *, action_items: int = 0, decisions: int = 0) -> dict[str, Any]:
    """把会议 ORM 对象转成列表用的响应字典。"""
    data = MeetingDTO.model_validate(obj).model_dump(mode="json")
    data["action_item_count"] = action_items
    data["decision_count"] = decisions
    return data


def meeting_detail_dto(
    obj: Any, *, action_items: list[dict[str, Any]], decisions: list[dict[str, Any]]
) -> dict[str, Any]:
    """把会议 ORM 对象转成详情响应字典（含待办与决策）。"""
    data = MeetingDetailDTO.model_validate(obj).model_dump(mode="json")
    data["action_item_count"] = len(action_items)
    data["decision_count"] = len(decisions)
    data["action_items"] = action_items
    data["decisions"] = decisions
    return data


class MeetingCreateRequest(ApiModel):
    """新建会议（只登记原始记录，不做任何抽取）。"""

    title: str = Field(min_length=1, max_length=200)
    held_at: datetime | None = None
    participants: list[str] = Field(default_factory=list, max_length=50)
    project_id: uuid.UUID | None = None
    transcript: str | None = Field(default=None, max_length=200_000)

    @field_validator("held_at")
    @classmethod
    def _ensure_tz(cls, value: datetime | None) -> datetime | None:
        """未带时区的 held_at 按 Asia/Shanghai 解释，与系统时钟口径一致。"""
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=TZ)
        return value

    @field_validator("participants")
    @classmethod
    def _clean_participants(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item and item.strip()]


class ActionItemPatch(ApiModel):
    """待办部分更新。`status` 用 str 承接，非法值由 service 统一报 10001。"""

    status: str | None = Field(default=None, max_length=16)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    owner_id: uuid.UUID | None = None
    due_date: date | None = None


class DecisionCreateRequest(ApiModel):
    """新建决策；`status` 省略时为 proposed。"""

    statement: str = Field(min_length=1, max_length=2000)
    project_id: uuid.UUID | None = None
    meeting_id: uuid.UUID | None = None
    status: str | None = Field(default=None, max_length=16)


class DecisionPatch(ApiModel):
    """决策部分更新：确认写 decided_at；只有已确认的决策才能转为 superseded。"""

    statement: str | None = Field(default=None, min_length=1, max_length=2000)
    project_id: uuid.UUID | None = None
    status: str | None = Field(default=None, max_length=16)


class StructureResult(ApiModel):
    """结构化结果：`data_quality=insufficient` 表示原文不足，未写入任何数据。"""

    meeting_id: uuid.UUID
    status: str
    summary: str | None = None
    degraded: bool = False
    data_quality: DataQualityLevel = "ok"
    reason: str | None = None
    idempotent: bool = False
    unresolved_owners: list[str] = Field(default_factory=list)
    action_items: list[ActionItemDTO] = Field(default_factory=list)
    decisions: list[DecisionDTO] = Field(default_factory=list)


class ConfirmResult(ApiModel):
    """确认结果；重复确认时 `idempotent=true`，不产生新数据。"""

    meeting_id: uuid.UUID
    status: str
    idempotent: bool = False
    action_item_count: int = 0
    decision_count: int = 0

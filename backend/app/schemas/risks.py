"""风险域数据契约（docs/22 §22.2.1、§22.2.3）。

约定：
- 数据库只存小写等级（low/medium/high/critical），接口对外统一首字母大写；
  `normalize_level()` 同时接受大小写，供查询参数与请求体复用；
- 预警状态只允许 open/acknowledged/resolved 三态（docs/22 §22.5），
  `dismissed` / `ignored` 由接口层折算成 `resolved` + `resolution=false_positive`；
- 评分结论一律带 `trace`，满足 docs/21「数字必须可回溯」的硬要求。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from ..core.errors import validation
from .common import ApiModel, DataQuality, SourceRef, Trace

# 四类风险，顺序即主风险并列时的优先级（docs/22 §22.4.3）
RISK_TYPES: tuple[str, ...] = ("schedule", "overdue", "workload", "dependency")
LEVELS: tuple[str, ...] = ("low", "medium", "high", "critical")
ALERT_STATUSES: tuple[str, ...] = ("open", "acknowledged", "resolved")

_LEVEL_ALIASES: dict[str, str] = {level: level for level in LEVELS}
_LEVEL_ALIASES.update({level.capitalize(): level for level in LEVELS})
_STATUS_ALIASES: dict[str, str] = {status: status for status in ALERT_STATUSES}
_STATUS_ALIASES.update({"dismissed": "resolved", "ignored": "resolved"})

ResolutionType = Literal["false_positive", "fixed", "accepted", "duplicate"]


def normalize_level(value: str | None) -> str | None:
    """把 `Low` / `low` / `LOW` 统一成小写库值；非法值抛 422。"""
    if value is None:
        return None
    level = _LEVEL_ALIASES.get(value.strip())
    if level is None:
        raise validation(f"非法风险等级：{value}", field="level")
    return level


def normalize_status(value: str | None) -> str | None:
    """把对外状态折算成库值；`dismissed`/`ignored` 归并为 `resolved`。"""
    if value is None:
        return None
    status = _STATUS_ALIASES.get(value.strip().lower())
    if status is None:
        raise validation(f"非法预警状态：{value}", field="status")
    return status


def capitalize_level(level: str) -> str:
    """库内小写等级 → 对外展示值（low → Low）。"""
    return level.strip().capitalize()


class RecomputeRequest(ApiModel):
    """重算请求：省略 project_id 时重算 Workspace 内全部项目。"""

    project_id: uuid.UUID | None = None


class RiskSnapshotDTO(ApiModel):
    """风险快照出参。`level` 首字母大写，`factors` 内含复合分与 data_quality。"""

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    task_external_id: str | None = None
    risk_type: str
    score: float
    level: str
    algorithm_version: str
    factors: dict[str, Any] = Field(default_factory=dict)
    sources: list[SourceRef] = Field(default_factory=list)
    primary_risk_type: str | None = None
    data_quality: DataQuality = Field(default_factory=DataQuality)
    computed_at: datetime
    created_at: datetime | None = None
    trace: Trace | None = None


class RecomputeResult(ApiModel):
    """重算结果：快照明细 + 告警生成/复用计数。"""

    run_id: str
    computed: int
    skipped: int
    snapshots: list[RiskSnapshotDTO] = Field(default_factory=list)
    alerts_created: int = 0
    alerts_reused: int = 0
    data_quality: DataQuality = Field(default_factory=DataQuality)


class AlertDTO(ApiModel):
    """预警出参。`risk_type` 从 `dedup_key` 反推，DB 无独立列。"""

    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    risk_snapshot_id: uuid.UUID | None = None
    risk_type: str | None = None
    dedup_key: str
    level: str
    title: str
    detail: str | None = None
    status: str
    resolved_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AlertUpdateRequest(ApiModel):
    """预警动作请求：状态机由接口层校验（docs/22 §22.5）。"""

    status: str
    note: str | None = None
    resolution: ResolutionType | None = None

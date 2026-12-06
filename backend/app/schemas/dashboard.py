"""Dashboard DTO（M10）：概览、按项目聚合、自然语言问答（docs/20 §20.2）。

字段口径（docs/20 §20.2 / §20.5）：
- `kpis` 全部来自真实聚合，缺失维度用 `data_quality.missing` 标记而非填 0；
- `risks` 用小写等级键（与 `risk.risk_snapshots.level` 一致），项目级 `risk_level`
  用文档里的首字母大写形式（Critical/High/Medium/Low），由服务层显式映射；
- 指标项一律带 `basis[]`，回答文本里的数字只能来自 `basis[].value`。
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import Field

from .common import ApiModel, SourceRef
from .core import DataQuality, ProjectDTO

RISK_LEVELS: tuple[str, ...] = ("critical", "high", "medium", "low")
#: DB 小写等级 → docs/20 §20.2 `RiskLevel` 首字母大写
RISK_LEVEL_LABELS: dict[str, str] = {
    "critical": "Critical",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
}


class KpiDTO(ApiModel):
    """概览 KPI 卡片。"""

    project_count: int = 0
    active_projects: int = 0
    open_tasks: int = 0
    overdue_tasks: int = 0
    high_risk_count: int = 0
    open_alerts: int = 0
    meetings_this_week: int = 0


class RiskCountsDTO(ApiModel):
    """四级风险分布（按项目的最新快照计数）。"""

    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0

    def total(self) -> int:
        return self.critical + self.high + self.medium + self.low


class AlertItemDTO(ApiModel):
    """概览里的「最近告警」条目。"""

    id: uuid.UUID
    project_id: uuid.UUID | None = None
    level: str
    title: str
    status: str
    created_at: datetime


class OverviewProjectDTO(ApiModel):
    """概览里的项目卡片（项目 + 风险 + 任务计数）。"""

    id: uuid.UUID
    code: str
    name: str
    status: str
    progress: float = 0.0
    due_date: date | None = None
    risk_score: float | None = None
    risk_level: str | None = None
    task_total: int = 0
    task_open: int = 0


class OverviewDTO(ApiModel):
    """`GET /dashboard/overview` 响应体。"""

    workspace_id: uuid.UUID
    workspace_name: str
    timezone: str = "Asia/Shanghai"
    projects: list[OverviewProjectDTO] = Field(default_factory=list)
    kpis: KpiDTO = Field(default_factory=KpiDTO)
    risks: RiskCountsDTO = Field(default_factory=RiskCountsDTO)
    tasks_by_status: dict[str, int] = Field(default_factory=dict)
    recent_alerts: list[AlertItemDTO] = Field(default_factory=list)
    data_quality: DataQuality = Field(default_factory=DataQuality)
    updated_at: datetime


class ProjectStatDTO(ApiModel):
    """`GET /dashboard/projects` 单项：项目 DTO + 风险与任务聚合。"""

    project: ProjectDTO
    risk_score: float | None = None
    risk_level: str | None = None
    task_total: int = 0
    task_done: int = 0
    overdue: int = 0
    open_alerts: int = 0


class DashboardProjectsDTO(ApiModel):
    """`GET /dashboard/projects` 响应体。"""

    items: list[ProjectStatDTO] = Field(default_factory=list)
    computed_at: datetime
    data_quality: DataQuality = Field(default_factory=DataQuality)


class BasisItemDTO(ApiModel):
    """指标依据：回答里出现的每个数字都能在这里找到出处。"""

    label: str
    metric: str
    value: Any = None
    formula: str = ""


class QueryAnswerDTO(ApiModel):
    """`GET /dashboard/query` 响应体（意图未命中白名单时 `intent = null`）。"""

    intent: str | None = None
    intent_confidence: float = 0.0
    answer: str = ""
    unsupported: bool = False
    basis: list[BasisItemDTO] = Field(default_factory=list)
    sources: list[SourceRef] = Field(default_factory=list)
    data_quality: DataQuality = Field(default_factory=DataQuality)
    computed_at: datetime

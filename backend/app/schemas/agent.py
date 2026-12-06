"""Agent 运行域 DTO（M09）：运行记录与工具调用轨迹（docs/18 §18.6、docs/21 §21.6）。

追溯口径：每次任务草案生成都落一条 `purpose='task_breakdown'` 的运行记录，
草案行用 `run_id` 引用它，从而回答「这段拆条是模型给的还是规则给的」。
因此这里只做只读投影，不允许通过 API 改写运行记录。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from .common import ApiModel

RunStatus = Literal["running", "succeeded", "failed", "degraded"]
ToolCallStatus = Literal["ok", "error"]
AgentPurpose = Literal["task_breakdown", "meeting_minutes", "risk_explain", "memory_extract"]


class ToolCallDTO(ApiModel):
    """单次工具调用：名称、入参、结果状态与耗时。"""

    id: uuid.UUID
    tool_name: str
    status: ToolCallStatus
    arguments: dict[str, Any] = {}
    result: dict[str, Any] | None = None
    latency_ms: int | None = None
    created_at: datetime


class AgentRunDTO(ApiModel):
    """运行记录摘要：列表页用，不含大字段 `input` / `output`。"""

    id: uuid.UUID
    workspace_id: uuid.UUID
    agent_name: str
    purpose: str
    status: RunStatus
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int | None = None
    degraded: bool = False
    created_at: datetime
    finished_at: datetime | None = None


class AgentRunDetailDTO(AgentRunDTO):
    """运行记录详情：追加输入/输出与工具调用轨迹。"""

    input: dict[str, Any] = {}
    output: dict[str, Any] | None = None
    tool_calls: list[ToolCallDTO] = []

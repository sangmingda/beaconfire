"""Agent 运行域服务（M09）：运行记录只读查询与轨迹追溯。

设计约束（docs/18 §18.6、docs/21 §21.6）：
- 运行记录只读：写入只发生在草案生成链路内部，API 不提供变更入口；
- 列表默认按 `created_at` 倒序，支持 `purpose` / `status` 过滤；
- 详情附带工具调用轨迹，回答「这次拆条到底查了什么、模型有没有降级」。
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import not_found
from ..models.agent import AgentRun
from ..repositories.agent import AgentRunRepository, AgentToolCallRepository
from ..schemas.agent import AgentRunDTO, AgentRunDetailDTO, ToolCallDTO
from ..schemas.common import page_params, paginate


def _run_dto(row: AgentRun) -> AgentRunDTO:
    return AgentRunDTO(
        id=row.id,
        workspace_id=row.workspace_id,
        agent_name=row.agent_name,
        purpose=row.purpose,
        status=row.status,
        model=row.model,
        tokens_in=row.tokens_in,
        tokens_out=row.tokens_out,
        latency_ms=row.latency_ms,
        degraded=row.degraded,
        created_at=row.created_at,
        finished_at=row.finished_at,
    )


class AgentService:
    """运行记录查询用例；数据库访问全部走 repository。"""

    def __init__(self, session: AsyncSession, workspace_id: uuid.UUID) -> None:
        self.runs = AgentRunRepository(session, workspace_id)
        self.tool_calls = AgentToolCallRepository(session, workspace_id)

    async def list_runs(
        self,
        *,
        purpose: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """运行记录分页列表；`degraded` 会在行内直接暴露，便于排查降级。"""
        page, page_size = page_params(page, page_size)
        rows, total = await self.runs.page_runs(
            purpose=purpose, status=status, page=page, page_size=page_size
        )
        return paginate([_run_dto(row).model_dump(mode="json") for row in rows],
                        total, page, page_size)

    async def get_run(self, run_id: uuid.UUID) -> dict[str, Any]:
        """运行记录详情；缺失或跨 Workspace 一律 10004。"""
        row = await self.runs.get(run_id)
        if row is None:
            raise not_found("Agent 运行记录不存在")
        calls = await self.tool_calls.list_by_run(row.id)
        detail = AgentRunDetailDTO(
            **_run_dto(row).model_dump(),
            input=row.input or {},
            output=row.output,
            tool_calls=[
                ToolCallDTO(
                    id=call.id,
                    tool_name=call.tool_name,
                    status=call.status,
                    arguments=call.arguments or {},
                    result=call.result,
                    latency_ms=call.latency_ms,
                    created_at=call.created_at,
                )
                for call in calls
            ],
        )
        return detail.model_dump(mode="json")

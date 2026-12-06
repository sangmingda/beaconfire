"""任务引擎服务包（docs/21）。

公开面只有两样：`TaskDraftService`（§21.3 的六个用例）与 `TaskEngineConfig`（§21.2.4 配置）。
纯算法模块（`text` / `scoring` / `breakdown`）属于内部实现，单测需要时直接从子模块导入，
避免把内部函数写进包的公开面。路由侧的服务装配放在 `app/api/tasks.py`，因为它要用到
适配器工厂与当前请求的 Workspace/时钟，留在服务包里会造成反向依赖。
"""
from __future__ import annotations

from .config import TaskEngineConfig
from .service import DRAFT_ALGORITHM, TASK_ALGORITHM, TaskDraftService

__all__ = [
    "DRAFT_ALGORITHM",
    "TASK_ALGORITHM",
    "TaskDraftService",
    "TaskEngineConfig",
]

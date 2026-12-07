"""Beaconfire 后端入口。

约定（docs/18 §18.4、§18.7）：
- 所有业务接口挂在 `/api/v1` 下，`/healthz` 不带前缀；
- 成功返回 `{code:0,message:"success",data,request_id}`，失败返回 `{code,message,detail,request_id}`；
- 模块路由按 `app/api/<module>.py` 组织，缺失时跳过并记日志，便于并行开发。
"""
from __future__ import annotations

import importlib
import logging

from fastapi import FastAPI
from fastapi.routing import APIRouter
from sqlalchemy import text

from .core import envelope
from .core.config import get_settings
from .core.db import get_engine, get_sessionmaker

logger = logging.getLogger("beaconfire")

# 模块路由清单：模块未实现时跳过，不阻塞其他模块
#
# 追加说明（extra 模块）：Starlette 按**注册顺序**匹配路由，而 `api/extra.py` 里的
# `GET /tasks/drafts` 会被既有的 `GET /tasks/{task_id}`（`task_id` 是 `str`）抢先命中，
# 所以 extra 必须比 tasks 先注册。这里用一个独立的优先清单表达这件事，
# `MODULE_ROUTERS` 本身的顺序保持原样不动。
PRIORITY_ROUTERS = ("extra",)  # 追加式接口（前端契约补齐）

MODULE_ROUTERS = (
    "core_api",
    "dashboard",
    "tasks",
    "risks",
    "collab",
    "memory",
    "plane",
    "agent",
    "extra",  # 追加式接口（前端契约补齐），只新增路由，不改动既有模块
)


def _collect_routers() -> APIRouter:
    router = APIRouter()
    # 优先清单在前，其余模块相对顺序不变；`dict.fromkeys` 去重，避免同一模块被注册两次
    for name in dict.fromkeys((*PRIORITY_ROUTERS, *MODULE_ROUTERS)):
        try:
            module = importlib.import_module(f".api.{name}", __package__)
        except ModuleNotFoundError:
            logger.warning("模块路由缺失，已跳过：%s", name)
            continue
        router.include_router(module.router)
    return router


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app = FastAPI(title="Beaconfire", version="1.5.0")
    envelope.install_middleware(app)
    envelope.install_error_handlers(app)
    app.include_router(_collect_routers(), prefix=settings.api_prefix)

    @app.get("/healthz")
    async def healthz() -> dict[str, object]:
        db_ok = True
        try:
            async with get_sessionmaker()() as session:
                await session.execute(text("SELECT 1"))
        except Exception as exc:  # pragma: no cover - 仅探活
            db_ok = False
            logger.warning("healthz 数据库探活失败：%s", exc)
        engine = get_engine()
        return envelope.ok(
            {
                "status": "ok" if db_ok else "degraded",
                "app_mode": settings.app_mode,
                "db": db_ok,
                "dialect": engine.dialect.name,
                "version": app.version,
            }
        )

    return app


app = create_app()

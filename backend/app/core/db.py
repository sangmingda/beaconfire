"""数据库引擎与会话。

本地 SQLite 用 schema_translate_map 把 `core`/`memory` 等 schema 压平成单库表名，
Linux PostgreSQL 保留真实 schema（docs/18 §18.7.3）。所有表名必须全局唯一。
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import MetaData, event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings

SCHEMAS = ("core", "memory", "collab", "risk", "integration", "agent", "audit")
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}

metadata_obj = MetaData(naming_convention=NAMING_CONVENTION)

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def schema_translate(url: str) -> dict[str, Any]:
    return {name: None for name in SCHEMAS} if is_sqlite(url) else {}


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        kwargs: dict[str, Any] = {"echo": settings.db_echo, "future": True}
        if is_sqlite(settings.database_url):
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_async_engine(settings.database_url, **kwargs)
        # 引擎级 execution_options 对建表 DDL、会话与原生 SQL 一并生效，
        # 因此 SQLite 上 core.users 会被压平成 users（docs/18 §18.7.3）。
        translate = schema_translate(settings.database_url)
        if translate:
            _engine = _engine.execution_options(schema_translate_map=translate)
        if is_sqlite(settings.database_url):

            @event.listens_for(_engine.sync_engine, "connect")
            def _fk_on(dbapi_conn, _record):  # type: ignore[no-untyped-def]
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.close()

    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(get_engine(), expire_on_commit=False, class_=AsyncSession)
    return _sessionmaker


def session_kwargs() -> dict[str, Any]:
    """会话级执行选项。

    注意：`AsyncSession` **没有** `execution_options()` 方法，schema 翻译只能挂在
    engine 上（见 `get_engine()`）。此函数保留给需要读取该映射的调用方。
    """
    settings = get_settings()
    return {"schema_translate_map": schema_translate(settings.database_url)}


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """显式会话作用域：服务层、脚本与测试统一用这个（自动提交/回滚）。"""
    async with get_sessionmaker()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖版本，语义与 `session_scope()` 一致。"""
    async with session_scope() as session:
        yield session


async def create_all() -> None:
    from .. import models  # noqa: F401  确保 18 张表全部注册到 Base.metadata
    from ..models import base as model_base

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(model_base.Base.metadata.create_all)


async def reset_engine() -> None:
    """测试用：丢弃缓存引擎与会话工厂。"""
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None

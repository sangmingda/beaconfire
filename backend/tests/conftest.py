"""pytest 全局夹具（docs/27 §27.3）。"""
from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

_VAR = Path(__file__).resolve().parents[1] / "var"
_VAR.mkdir(parents=True, exist_ok=True)
# 注意：不要用系统临时目录。本机沙箱只保证工作区内可写，sqlite 在 %TEMP% 下
# 会直接报 "unable to open database file"（C 层 open 被拒），与代码无关。
_DB_PATH = _VAR / f"test-{os.getpid()}.db"
_DB_PATH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_DB_PATH.as_posix()}"
os.environ.setdefault("APP_MODE", "demo")

from app.core import clock as clock_module  # noqa: E402
from app.core import db as db_module  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.clock import FixedClock  # noqa: E402

FIXED_NOW = datetime.fromisoformat("2026-12-06T09:00:00+08:00")


@pytest.fixture(scope="session", autouse=True)
def _settings_ready() -> Iterator[None]:
    get_settings.cache_clear()
    yield


@pytest.fixture(autouse=True)
def fixed_clock() -> Iterator[FixedClock]:
    fc = FixedClock(FIXED_NOW)
    clock_module.set_clock(fc)
    yield fc
    clock_module.set_clock(clock_module.SystemClock())


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """测试期间禁止真实网络（docs/27 §27.4.4）。E2E 层不启用。

    注意：Windows 上 asyncio 事件循环的自管道走 `socket.socketpair()`，
    其退化实现是连 127.0.0.1 的 TCP，因此**必须放行回环地址**，否则连事件循环都建不起来。
    """
    if request.node.get_closest_marker("e2e"):
        return
    import socket

    loopback = {"127.0.0.1", "::1", "localhost", ""}
    real_connect = socket.socket.connect
    real_create_connection = socket.create_connection

    def _host_of(address: object) -> str:
        if isinstance(address, tuple) and address:
            return str(address[0])
        return str(address)

    def _blocked_connect(self: socket.socket, address: object, *args: object, **kwargs: object) -> None:
        if _host_of(address) in loopback:
            return real_connect(self, address, *args, **kwargs)  # type: ignore[arg-type]
        raise AssertionError("测试期间禁止真实网络访问")

    def _blocked_create_connection(address: object, *args: object, **kwargs: object) -> socket.socket:
        if _host_of(address) in loopback:
            return real_create_connection(address, *args, **kwargs)  # type: ignore[arg-type]
        raise AssertionError("测试期间禁止真实网络访问")

    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    monkeypatch.setattr(socket, "create_connection", _blocked_create_connection)


@pytest.fixture
async def db() -> AsyncIterator[None]:
    await db_module.reset_engine()
    await db_module.create_all()
    yield
    engine = db_module.get_engine()
    async with engine.begin() as conn:
        from app.models.base import Base

        await conn.run_sync(Base.metadata.drop_all)
    await db_module.reset_engine()


@pytest.fixture
async def session(db: None) -> AsyncIterator[object]:
    async with db_module.get_sessionmaker()() as s:
        yield s
        await s.commit()


@pytest.fixture
async def client(db: None) -> AsyncIterator[object]:
    import httpx

    from app.main import create_app

    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def workspace(session: object) -> AsyncIterator[dict[str, object]]:
    """默认 Workspace + 一个成员 + 两个项目。"""
    from app.models.core import Project, User, Workspace, WorkspaceMember

    user = User(email="demo@beaconfire.local", display_name="演示用户")
    session.add(user)  # type: ignore[attr-defined]
    await session.flush()  # type: ignore[attr-defined]
    ws = Workspace(name="烽火台演示空间", slug="beaconfire", owner_id=user.id)
    session.add(ws)  # type: ignore[attr-defined]
    await session.flush()  # type: ignore[attr-defined]
    session.add(  # type: ignore[attr-defined]
        WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner", is_default=True)
    )
    today = FIXED_NOW.date()
    p1 = Project(
        workspace_id=ws.id,
        code="BF",
        name="烽火台平台",
        status="active",
        owner_id=user.id,
        start_date=today - timedelta(days=30),
        due_date=today + timedelta(days=20),
        progress=Decimal("45.00"),
    )
    p2 = Project(
        workspace_id=ws.id,
        code="OPS",
        name="运维自动化",
        status="active",
        owner_id=user.id,
        start_date=today - timedelta(days=60),
        due_date=today + timedelta(days=5),
        progress=Decimal("70.00"),
    )
    session.add_all([p1, p2])  # type: ignore[attr-defined]
    await session.commit()  # type: ignore[attr-defined]
    yield {"user": user, "workspace": ws, "projects": [p1, p2], "today": today}

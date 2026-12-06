"""PostgreSQL 16 实证用例（`requires_pg`）。

只在提供了 `BEACONFIRE_PG_URL` 时运行，例如：
    $env:BEACONFIRE_PG_URL="postgresql+asyncpg://beaconfire:beaconfire@127.0.0.1:5433/beaconfire"

覆盖 docs/27 §27.4 要求「需要真实 PG 才能验证」的三件事：
1. `database/init/*.sql` 建出的库与 ORM 元数据逐表逐列一致（无漂移）；
2. 唯一约束 / 外键 / CHECK 在 PG 上真的存在（SQLite 上无法证明）；
3. ORM 写入—读取往返在 PG 方言下可用（asyncpg 驱动）。
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest

pytestmark = pytest.mark.requires_pg

PG_URL = os.environ.get("BEACONFIRE_PG_URL", "")

if not PG_URL:  # pragma: no cover - 无 PG 时整模块跳过
    pytest.skip("未设置 BEACONFIRE_PG_URL，跳过 PostgreSQL 实证", allow_module_level=True)

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app import models  # noqa: E402,F401  注册 19 张表
from app.models.base import Base  # noqa: E402
from app.models.core import Project, User, Workspace  # noqa: E402
from app.models.risk import RiskSnapshot  # noqa: E402


@pytest.fixture()
async def pg_engine():
    # 必须是函数级：pytest-asyncio 每个用例用新的事件循环，
    # 模块级引擎会把 asyncpg 连接绑在已关闭的循环上（'Event loop is closed'）。
    engine = create_async_engine(PG_URL, future=True)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture()
async def pg_session(pg_engine):
    maker = async_sessionmaker(pg_engine, expire_on_commit=False)
    async with maker() as session:
        yield session
        await session.rollback()


async def test_pg_tables_match_orm(pg_engine) -> None:
    """DDL 建出的 (schema, table) 集合必须与 ORM 元数据完全一致。"""
    expected = {(t.schema, t.name) for t in Base.metadata.tables.values()}
    async with pg_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "select table_schema, table_name from information_schema.tables "
                "where table_schema = any(:schemas)"
            ),
            {"schemas": sorted({s for s, _ in expected})},
        )
        actual = {(r[0], r[1]) for r in rows}
    assert actual == expected, f"缺少 {expected - actual}，多余 {actual - expected}"
    assert len(expected) == 19


async def test_pg_columns_match_orm(pg_engine) -> None:
    """逐表比对列名集合，防止 DDL 漏列或改名后未同步。"""
    async with pg_engine.connect() as conn:
        for table in Base.metadata.tables.values():
            rows = await conn.execute(
                text(
                    "select column_name from information_schema.columns "
                    "where table_schema = :s and table_name = :t"
                ),
                {"s": table.schema, "t": table.name},
            )
            actual = {r[0] for r in rows}
            expected = {c.name for c in table.columns}
            assert actual == expected, f"{table.schema}.{table.name} 列不一致：{actual ^ expected}"


async def test_pg_constraints_present(pg_engine) -> None:
    """唯一约束、CHECK、外键数量必须与 docs/19 的登记一致。"""
    async with pg_engine.connect() as conn:
        uniq = (
            await conn.execute(
                text(
                    "select count(*) from information_schema.table_constraints "
                    "where constraint_type = 'UNIQUE' and table_schema = any(:s)"
                ),
                {"s": ["core", "memory", "collab", "risk", "integration", "agent", "audit"]},
            )
        ).scalar_one()
        checks = (
            await conn.execute(
                text(
                    "select count(*) from information_schema.table_constraints "
                    "where constraint_type = 'CHECK' and table_schema = any(:s)"
                ),
                {"s": ["core", "memory", "collab", "risk", "integration", "agent", "audit"]},
            )
        ).scalar_one()
        fks = (
            await conn.execute(
                text(
                    "select count(*) from information_schema.table_constraints "
                    "where constraint_type = 'FOREIGN KEY' and table_schema = any(:s)"
                ),
                {"s": ["core", "memory", "collab", "risk", "integration", "agent", "audit"]},
            )
        ).scalar_one()
    assert uniq >= 12, f"唯一约束偏少：{uniq}"
    assert checks >= 27, f"CHECK 偏少：{checks}"
    assert fks >= 38, f"外键偏少：{fks}"


async def test_pg_write_read_roundtrip(pg_session) -> None:
    """PG 方言下的写入—读取往返，含 Numeric(4,1) 精度。"""
    user = User(email=f"pg-{uuid.uuid4().hex[:8]}@probe.local", display_name="PG 探针用户")
    pg_session.add(user)
    await pg_session.flush()

    ws = Workspace(slug=f"pg-probe-{uuid.uuid4().hex[:8]}", name="PG 探针", owner_id=user.id)
    pg_session.add(ws)
    await pg_session.flush()

    project = Project(
        workspace_id=ws.id,
        code=f"PG{uuid.uuid4().hex[:4].upper()}",
        name="PG 探针项目",
        progress=Decimal("0.00"),
        status="active",
    )
    pg_session.add(project)
    await pg_session.flush()

    snap = RiskSnapshot(
        workspace_id=ws.id,
        project_id=project.id,
        task_external_id=None,
        risk_type="schedule",
        score=Decimal("33.5"),
        level="medium",
        algorithm_version="risk-score/v1",
        factors={"why": "探针"},
        sources=[{"type": "task", "id": "probe"}],
        computed_at=datetime.now(timezone.utc),
    )
    pg_session.add(snap)
    await pg_session.flush()
    await pg_session.refresh(snap)

    assert snap.score == Decimal("33.5")
    assert snap.level == "medium"


async def test_pg_ddl_is_idempotent(pg_engine) -> None:
    """`create_all(checkfirst=True)` 在已建表的库上应零副作用。"""
    async with pg_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, checkfirst=True)

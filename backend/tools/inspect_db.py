"""离线检视 SQLite 库（`backend/var/beaconfire.db`）的表与行数。

PostgreSQL 侧请直接用 psql，例如：
    docker exec beaconfire-postgres psql -U beaconfire -d beaconfire -c "\\dt core.*"
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "var" / "beaconfire.db"

# 19 张业务表（docs/19-core-data.md §19.2，DDL 见 database/init/）
TABLES = (
    "users",
    "workspaces",
    "workspace_members",
    "projects",
    "memory_items",
    "memory_sources",
    "memory_relations",
    "meetings",
    "action_items",
    "decisions",
    "risk_snapshots",
    "alerts",
    "connectors",
    "external_objects",
    "webhook_events",
    "agent_runs",
    "agent_tool_calls",
    "task_drafts",
    "audit_logs",
)


def main() -> None:
    if not DB.exists():
        raise SystemExit(f"数据库不存在：{DB}（先运行 python -m app.demo）")
    con = sqlite3.connect(DB)
    try:
        names = [
            r[0]
            for r in con.execute(
                "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
            )
        ]
        print("tables:", len(names))
        print(", ".join(names))
        missing = [t for t in TABLES if t not in names]
        if missing:
            print("missing:", ", ".join(missing))
        for t in TABLES:
            if t in names:
                print(f"{t}: {con.execute(f'select count(*) from {t}').fetchone()[0]}")
        idx = con.execute(
            "select count(*) from sqlite_master where type='index' and (name like 'ix_%' or name like 'uq_%')"
        ).fetchone()[0]
        print("indexes:", idx)
    finally:
        con.close()


if __name__ == "__main__":
    main()

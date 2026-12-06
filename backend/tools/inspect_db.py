import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "var" / "beaconfire.db"
con = sqlite3.connect(db)
names = [
    r[0]
    for r in con.execute(
        "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
    )
]
print("tables:", len(names))
print(", ".join(names))
for t in (
    "users",
    "workspaces",
    "workspace_members",
    "projects",
    "external_objects",
    "meetings",
    "action_items",
    "decisions",
    "memory_items",
    "memory_sources",
    "risk_snapshots",
    "alerts",
    "connectors",
    "webhook_events",
):
    print(f"{t}: {con.execute(f'select count(*) from {t}').fetchone()[0]}")
print("indexes:", con.execute("select count(*) from sqlite_master where type='index' and name like 'ix_%' or name like 'uq_%'").fetchone()[0])

"""对照 ORM 元数据与 database/init/*.sql 的约束/索引命名，输出漂移清单。

用法：python tools/check_ddl_drift.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / ".pylibs"))

from app import models  # noqa: E402,F401
from app.models.base import Base  # noqa: E402


def orm_names() -> tuple[set[str], set[str]]:
    cons: set[str] = set()
    idx: set[str] = set()
    for table in Base.metadata.tables.values():
        for c in table.constraints:
            if c.name:
                cons.add(c.name)
        for i in table.indexes:
            if i.name:
                idx.add(i.name)
    return cons, idx


def sql_names() -> tuple[set[str], set[str]]:
    cons: set[str] = set()
    idx: set[str] = set()
    for path in sorted((BACKEND.parent / "database" / "init").glob("0*.sql")):
        text = path.read_text(encoding="utf-8")
        cons.update(re.findall(r"CONSTRAINT\s+(\w+)", text))
        idx.update(re.findall(r"CREATE (?:UNIQUE )?INDEX IF NOT EXISTS\s+(\w+)", text))
    return cons, idx


def main() -> int:
    oc, oi = orm_names()
    sc, si = sql_names()
    only_orm_c = sorted(n for n in oc - sc if not n.endswith("_pkey"))
    only_sql_c = sorted(sc - oc)
    only_orm_i = sorted(oi - si)
    only_sql_i = sorted(si - oi)
    for title, items in (
        ("ORM 独有约束", only_orm_c),
        ("SQL 独有约束", only_sql_c),
        ("ORM 独有索引", only_orm_i),
        ("SQL 独有索引", only_sql_i),
    ):
        print(f"[{title}] {len(items)}")
        for n in items:
            print("  ", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())

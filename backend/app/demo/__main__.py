"""写入演示数据：`python -m app.demo.seed`（幂等）。"""
from __future__ import annotations

import asyncio

from ..core.db import create_all, get_sessionmaker
from .seed import seed


async def main() -> None:
    await create_all()
    async with get_sessionmaker()() as session:
        result = await seed(session)
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    asyncio.run(main())

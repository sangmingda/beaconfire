"""可注入时钟。

业务代码一律通过 Clock.now() 取时间，禁止直接调用 datetime.now()，
否则测试无法复现（见 docs/18 §18.4 与 docs/27 §27.4.4）。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol

TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")


def now_tz() -> datetime:
    return datetime.now(tz=TZ)


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return now_tz()


class FixedClock:
    """测试用：可推进的固定时钟。"""

    def __init__(self, at: datetime | None = None) -> None:
        self._at = at or now_tz()

    def now(self) -> datetime:
        return self._at

    def advance(self, **kwargs: float) -> datetime:
        self._at = self._at + timedelta(**kwargs)
        return self._at

    def set(self, at: datetime) -> None:
        self._at = at


_clock: Clock = SystemClock()


def get_clock() -> Clock:
    return _clock


def set_clock(clock: Clock) -> None:
    global _clock
    _clock = clock

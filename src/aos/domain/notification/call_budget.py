"""How many calls the assistant's own Telegram account may place: per hour and per day.

A user account that rings too often gets limited by Telegram, and then the one call that
mattered does not go through. No clock is read here: the caller passes the instant. Counts
live in memory, so a restart starts them afresh.
"""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timedelta

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


class CallBudget:
    def __init__(self, per_hour: int, per_day: int) -> None:
        self._per_hour = max(1, per_hour)
        self._per_day = max(1, per_day)
        self._placed: deque[datetime] = deque()
        self._lock = threading.Lock()

    def refusal(self, now: datetime) -> str:
        """Why another call may not be placed now; empty when it may."""
        with self._lock:
            self._forget(now)
            if len(self._placed) >= self._per_day:
                return f"the limit of {self._per_day} calls a day is reached"
            last_hour = sum(1 for at in self._placed if now - at < HOUR)
            if last_hour >= self._per_hour:
                return f"the limit of {self._per_hour} calls an hour is reached"
            return ""

    def spend(self, now: datetime) -> None:
        with self._lock:
            self._placed.append(now)

    def _forget(self, now: datetime) -> None:
        while self._placed and now - self._placed[0] >= DAY:
            self._placed.popleft()

"""Is the shop open? A look every few minutes, and one message when it is not.

On 2026-12-31 both shops answered 502 and nobody was told. A look costs one small request and
sits on the team's round, so there is no worker. It speaks once when the shop goes down, after a
second look, and once when it is back. When this computer itself is offline it says nothing.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

LOOKS = 2
"""So many failed looks in a row before the owner hears of it: a deploy restarts the shop."""


@dataclass
class ShopWatch:
    host: str
    look: Callable[[str], str]
    """(host) -> what is wrong; empty when it answers. Raises OSError when we are offline."""
    tell: Callable[[str], None]
    zone: ZoneInfo
    every: timedelta = timedelta(minutes=5)
    enabled: bool = True
    _last: datetime | None = field(default=None, init=False)
    _failed: int = field(default=0, init=False)
    _since: datetime | None = field(default=None, init=False)
    _told: bool = field(default=False, init=False)

    def run_if_due(self, now: datetime) -> bool:
        if not self.enabled or not self.host:
            return False
        if self._last is not None and now - self._last < self.every:
            return False
        self._last = now
        try:
            wrong = self.look(self.host)
        except OSError:
            log.info("the shop could not be checked: this computer is offline")
            return False
        if wrong:
            self._down(now, wrong)
        else:
            self._up(now)
        return True

    def _down(self, now: datetime, wrong: str) -> None:
        self._failed += 1
        self._since = self._since or now
        if self._told or self._failed < LOOKS:
            return
        self._told = True
        since = self._since.astimezone(self.zone)
        self.tell(
            f"\U0001f534 {self.host} is down since {since:%H:%M} ({wrong}). "
            "Customers cannot open the shop; it needs a restart on the server."
        )

    def _up(self, now: datetime) -> None:
        if self._told and self._since is not None:
            minutes = max(1, round((now - self._since).total_seconds() / 60))
            self.tell(f"\U0001f7e2 {self.host} is open again, after about {minutes} minutes.")
        self._failed, self._since, self._told = 0, None, False

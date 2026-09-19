"""Holding the current mode, and the override that may be sitting on top of it.

The override is kept in the user-fact store rather than a new table: it is one
small piece of state about him, it expires on its own, and inventing a table
for it would be the sort of thing that makes a schema hard to read.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from aos.domain.context.mode import Context, Mode, may_interrupt, next_boundary, resolve
from aos.domain.memory.classification import Confidentiality
from aos.domain.scheduling.trigger import NotificationClass
from aos.ports.persistence.work import UserFactRepository

log = logging.getLogger(__name__)

OVERRIDE_KEY = "context.mode.override"
UNTIL_KEY = "context.mode.override_until"


@dataclass(frozen=True)
class Modes:
    facts: UserFactRepository
    zone: ZoneInfo
    now: Callable[[], datetime]

    def current(self) -> Context:
        local = self.now().astimezone(self.zone)
        return resolve(local, self._override(), self._until())

    def override(self, mode: Mode) -> Context:
        """Until the next boundary, and no longer.

        An override without an end is a switch he has to remember to flip
        back. He will not, and then the system is wrong all day.
        """
        local = self.now().astimezone(self.zone)
        until = next_boundary(local)
        self.facts.set(OVERRIDE_KEY, mode.value, Confidentiality.PERSONAL)
        self.facts.set(UNTIL_KEY, until.isoformat() if until else "", Confidentiality.PERSONAL)
        log.info("mode overridden to %s until %s", mode.value, until or "end of day")
        return self.current()

    def clear(self) -> Context:
        self.facts.set(OVERRIDE_KEY, "", Confidentiality.PERSONAL)
        self.facts.set(UNTIL_KEY, "", Confidentiality.PERSONAL)
        return self.current()

    def next_change(self) -> datetime:
        """When the current mode gives way, as a real instant.

        Anything held because of the mode is released here, so a held item has
        a definite moment it will arrive rather than waiting on a window that
        may not exist today.
        """
        local = self.now().astimezone(self.zone)
        boundary = next_boundary(local)
        if boundary is None:
            tomorrow = (local + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            return tomorrow
        return local.replace(hour=boundary.hour, minute=boundary.minute, second=0, microsecond=0)

    def may_interrupt_now(self, notification_class: NotificationClass) -> bool:
        return may_interrupt(self.current().mode, notification_class)

    def _override(self) -> Mode | None:
        stored = self.facts.get(OVERRIDE_KEY)
        if stored is None or not stored[0]:
            return None
        try:
            return Mode(stored[0])
        except ValueError:
            # A hand-edited fact should not take the system down.
            log.warning("unknown mode stored: %s", stored[0])
            return None

    def _until(self) -> time | None:
        stored = self.facts.get(UNTIL_KEY)
        if stored is None or not stored[0]:
            return None
        try:
            return time.fromisoformat(stored[0])
        except ValueError:
            return None

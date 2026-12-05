"""The header switch as three states over the one persisted pause, and the report on turning on.

ON is not paused. PAUSING is paused while a job still finishes its current step. OFF is paused
and idle. Only the pause itself is stored; the rest is read from the team when asked, so there
is nothing to keep in step and no thread watching it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

OFF_LINE = "I'm switched off; turn me on from the header."
"""What direct chat gets while off, said without asking a model."""

NAMES_SHOWN = 5


class PowerState(StrEnum):
    ON = "on"
    PAUSING = "pausing"
    OFF = "off"


@dataclass(frozen=True, slots=True)
class Power:
    state: PowerState
    since: datetime | None
    running: int

    def as_json(self) -> dict[str, object]:
        return {
            "state": self.state.value,
            "since": self.since.isoformat() if self.since else None,
            "running": self.running,
        }


def power_of(*, paused: bool, since: datetime | None, running: int) -> Power:
    if not paused:
        return Power(PowerState.ON, None, 0)
    return Power(PowerState.PAUSING if running else PowerState.OFF, since, running)


@dataclass(frozen=True, slots=True)
class Missed:
    """What happened while the switch was off."""

    since: datetime | None
    skipped: tuple[str, ...]
    held: int
    failed: int

    def says(self, zone: ZoneInfo | None) -> str:
        when = self.since.astimezone(zone).strftime("%H:%M") if self.since else "a moment ago"
        firings = f"{len(self.skipped)} scheduled firing{'s' if len(self.skipped) != 1 else ''}"
        if self.skipped:
            names = ", ".join(self.skipped[:NAMES_SHOWN])
            more = len(self.skipped) - NAMES_SHOWN
            firings += f" skipped ({names}{f' and {more} more' if more > 0 else ''})"
        else:
            firings += " skipped"
        jobs = f"{self.held} job{'s' if self.held != 1 else ''} held"
        return f"While I was off (since {when}): {firings}, {jobs}, {self.failed} failed."

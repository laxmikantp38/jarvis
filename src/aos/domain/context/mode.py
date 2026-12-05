"""Which situation he is in, and what that changes.

Mode is not a preference screen. It decides what may interrupt, how much the
system says, and which tools are even reachable - so getting it wrong is the
difference between a useful nudge and a Naxova prompt arriving while he is
sitting with a client.

Inferred from the clock and the week, because those are the signals that
actually exist. A manual override wins until the next boundary, and then the
inference takes over again: an override that never expires is a setting he has
to remember to undo, and he will not.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum

from aos.domain.scheduling.trigger import NotificationClass

TUESDAY, SATURDAY = 1, 5


class Mode(StrEnum):
    COMMUTE = "commute"
    WORK = "work"
    EVENING = "evening"
    CREATOR = "creator"
    PLANNING = "planning"

    @property
    def is_hands_free(self) -> bool:
        """No answer may end in "look at your screen" (FR-60)."""
        return self is Mode.COMMUTE

    @property
    def describe(self) -> str:
        return _MEANING[self]


_MEANING = {
    Mode.COMMUTE: "driving - audio only, nothing that needs a screen",
    Mode.WORK: "at the office - client work only, ventures held back",
    Mode.EVENING: "his own time - ventures, and the reel",
    Mode.CREATOR: "making something - the content pipeline",
    Mode.PLANNING: "thinking - goals, trajectory, decisions",
}

# What each mode holds back. Work Mode suppressing content and Naxova is a
# confidentiality rule, not a tidiness one (FR-61, section 26).
_SUPPRESSED: dict[Mode, frozenset[str]] = {
    Mode.COMMUTE: frozenset(),
    Mode.WORK: frozenset({"content", "etu", "naxova"}),
    Mode.EVENING: frozenset(),
    Mode.CREATOR: frozenset({"freelance"}),
    Mode.PLANNING: frozenset(),
}

# The quietest class that may still interrupt. Anything below it waits.
_INTERRUPT_FLOOR = {
    Mode.COMMUTE: NotificationClass.IMPORTANT,
    Mode.WORK: NotificationClass.IMPORTANT,
    Mode.EVENING: NotificationClass.NORMAL,
    Mode.CREATOR: NotificationClass.IMPORTANT,
    Mode.PLANNING: NotificationClass.NORMAL,
}

# Sentences a spoken answer may run to before it stops being an answer.
_VERBOSITY = {
    Mode.COMMUTE: 3,
    Mode.WORK: 2,
    Mode.EVENING: 5,
    Mode.CREATOR: 5,
    Mode.PLANNING: 8,
}


def suppressed_in(mode: Mode) -> frozenset[str]:
    return _SUPPRESSED[mode]


def may_interrupt(mode: Mode, notification_class: NotificationClass) -> bool:
    """Critical always gets through. That is what critical means."""
    if notification_class is NotificationClass.CRITICAL:
        return True
    return _RANK[notification_class] >= _RANK[_INTERRUPT_FLOOR[mode]]


def sentence_budget(mode: Mode) -> int:
    return _VERBOSITY[mode]


_RANK = {
    NotificationClass.INFORMATIONAL: 0,
    NotificationClass.NORMAL: 1,
    NotificationClass.IMPORTANT: 2,
    NotificationClass.CRITICAL: 3,
}


@dataclass(frozen=True, slots=True)
class Boundary:
    """A point in the day where the inferred mode changes."""

    at: time
    mode: Mode


# His real week. Tuesday to Saturday is the office; Sunday and Monday are not.
OFFICE_DAY: tuple[Boundary, ...] = (
    Boundary(time(0, 0), Mode.EVENING),
    Boundary(time(6, 0), Mode.PLANNING),
    Boundary(time(9, 45), Mode.COMMUTE),
    Boundary(time(10, 30), Mode.WORK),
    Boundary(time(19, 0), Mode.COMMUTE),
    Boundary(time(19, 30), Mode.EVENING),
    Boundary(time(21, 30), Mode.CREATOR),
)

FREE_DAY: tuple[Boundary, ...] = (
    Boundary(time(0, 0), Mode.EVENING),
    Boundary(time(6, 0), Mode.PLANNING),
    Boundary(time(10, 0), Mode.CREATOR),
    Boundary(time(14, 0), Mode.EVENING),
    Boundary(time(21, 30), Mode.CREATOR),
)


def boundaries_for(on: date) -> tuple[Boundary, ...]:
    return OFFICE_DAY if TUESDAY <= on.weekday() <= SATURDAY else FREE_DAY


def infer(moment: datetime) -> Mode:
    current = OFFICE_DAY[0].mode
    for boundary in boundaries_for(moment.date()):
        if moment.time() >= boundary.at:
            current = boundary.mode
    return current


def next_boundary(moment: datetime) -> time | None:
    """When an override stops applying. None means end of day."""
    later = [b.at for b in boundaries_for(moment.date()) if b.at > moment.time()]
    return min(later) if later else None


@dataclass(frozen=True, slots=True)
class Context:
    mode: Mode
    inferred: Mode
    until: time | None = None
    """Set only when overridden. The override dies at this boundary."""

    @property
    def is_overridden(self) -> bool:
        return self.mode is not self.inferred or self.until is not None

    def describe(self) -> str:
        if not self.is_overridden:
            return f"{self.mode.value} - {self.mode.describe}"
        until = f" until {self.until:%H:%M}" if self.until else " for the rest of today"
        return f"{self.mode.value} (you set this{until}) - {self.mode.describe}"


def resolve(moment: datetime, override: Mode | None, override_until: time | None) -> Context:
    """What mode is actually in force, given an override that may have lapsed."""
    inferred = infer(moment)
    if override is None:
        return Context(mode=inferred, inferred=inferred)
    if override_until is not None and moment.time() >= override_until:
        return Context(mode=inferred, inferred=inferred)
    return Context(mode=override, inferred=inferred, until=override_until)

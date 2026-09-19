"""Why something was chosen, kept where it can be found later.

The value is not the record. It is that a decision carries the condition under
which it should be revisited, so that "we decided not to build the app" can be
distinguished from "we decided not to build the app *because* we had no
Android users, and now we have four thousand".

Without a review trigger a decision journal is just a diary. With one it is a
thing that argues back.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum


class Status(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    """A later decision replaced it. The reasoning may still have been right."""
    INVALIDATED = "invalidated"
    """The ground it stood on moved."""


class TriggerKind(StrEnum):
    DATE = "date"
    THRESHOLD = "threshold"
    """A number crossing a line - users, revenue, traffic."""
    EVENT = "event"
    NEVER = "never"
    """Permitted, and recorded as a choice rather than an omission."""


@dataclass(frozen=True, slots=True)
class ReviewTrigger:
    kind: TriggerKind
    on: date | None = None
    metric: str = ""
    crosses: Decimal | None = None
    event: str = ""

    def __post_init__(self) -> None:
        if self.kind is TriggerKind.DATE and self.on is None:
            msg = "a date trigger needs a date"
            raise ValueError(msg)
        if self.kind is TriggerKind.THRESHOLD and (not self.metric or self.crosses is None):
            msg = "a threshold trigger needs a metric and a number to cross"
            raise ValueError(msg)
        if self.kind is TriggerKind.EVENT and not self.event:
            msg = "an event trigger needs an event"
            raise ValueError(msg)

    def describe(self) -> str:
        if self.kind is TriggerKind.DATE and self.on:
            return f"revisit on {self.on:%d %b %Y}"
        if self.kind is TriggerKind.THRESHOLD:
            return f"revisit if {self.metric} passes {self.crosses}"
        if self.kind is TriggerKind.EVENT:
            return f"revisit if {self.event}"
        return "no condition set - this stands until you change it"

    def has_fired(self, today: date, readings: dict[str, Decimal]) -> bool:
        if self.kind is TriggerKind.DATE and self.on is not None:
            return today >= self.on
        if self.kind is TriggerKind.THRESHOLD and self.crosses is not None:
            reading = readings.get(self.metric)
            return reading is not None and reading >= self.crosses
        # An event trigger fires when something records it, not on inspection.
        return False


@dataclass(frozen=True, slots=True)
class Decision:
    id: str
    statement: str
    reasoning: str
    decided_on: date
    recorded_at: datetime
    review: ReviewTrigger
    alternatives: tuple[str, ...] = ()
    expected: str = ""
    status: Status = Status.ACTIVE
    project_key: str = ""
    goal_key: str = ""
    superseded_by: str = ""
    revisit_note: str = ""

    def __post_init__(self) -> None:
        if not self.statement.strip():
            msg = "a decision with no statement records nothing"
            raise ValueError(msg)
        if not self.reasoning.strip():
            msg = (
                "a decision without its reasoning cannot be reviewed later, "
                "which is the only reason to keep it"
            )
            raise ValueError(msg)

    @property
    def still_holds(self) -> bool:
        return self.status is Status.ACTIVE

    def should_revisit(self, today: date, readings: dict[str, Decimal]) -> bool:
        return self.still_holds and self.review.has_fired(today, readings)

    def superseded(self, by: str, note: str = "") -> Decision:
        return replace(self, status=Status.SUPERSEDED, superseded_by=by, revisit_note=note)

    def invalidated(self, note: str) -> Decision:
        return replace(self, status=Status.INVALIDATED, revisit_note=note)

    def describe(self) -> str:
        lines = [
            f"{self.decided_on:%d %b %Y}: {self.statement}",
            f"  because {self.reasoning}",
        ]
        if self.alternatives:
            lines.append(f"  instead of: {', '.join(self.alternatives)}")
        if self.expected:
            lines.append(f"  expected: {self.expected}")
        lines.append(f"  {self.review.describe()}")
        if not self.still_holds:
            trailer = f" - {self.revisit_note}" if self.revisit_note else ""
            lines.append(f"  {self.status.value}{trailer}")
        return "\n".join(lines)

    def why(self) -> str:
        """The answer to "why didn't we...", short enough to be spoken."""
        validity = {
            Status.ACTIVE: "That still stands.",
            Status.SUPERSEDED: f"That has since been replaced by {self.superseded_by}.",
            Status.INVALIDATED: f"That no longer holds: {self.revisit_note}",
        }[self.status]
        return f"On {self.decided_on:%d %B}, {self.statement}, because {self.reasoning}. {validity}"

"""Getting louder until it works, then stopping.

A 06:00 nudge that arrives silently on a phone face-down on the other side of
the room has not woken anyone. So a critical wake escalates: a message, then a
louder message, then a noise the machine itself makes.

Two things matter as much as the escalation. It stops the moment he
acknowledges, and it stops on its own after the last step - an alarm that
cannot be turned off is an alarm that gets unplugged, and then the next one
does not fire either.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import IntEnum


class Step(IntEnum):
    MESSAGE = 0
    """The ordinary nudge. Usually enough."""

    INSIST = 1
    """Again, marked urgent. He may have glanced and forgotten."""

    ALARM = 2
    """Sound on the machine. This is the one that actually works."""

    GIVE_UP = 3
    """Stop. He is awake, or out, or has decided otherwise."""

    @property
    def makes_noise(self) -> bool:
        return self is Step.ALARM

    @property
    def is_finished(self) -> bool:
        return self is Step.GIVE_UP


# How long each step waits before the next. Short, because the whole sequence
# has to resolve inside the few minutes where waking still matters.
_WAIT = {
    Step.MESSAGE: timedelta(minutes=2),
    Step.INSIST: timedelta(minutes=3),
    Step.ALARM: timedelta(minutes=5),
}


@dataclass(frozen=True, slots=True)
class Escalation:
    key: str
    started_at: datetime
    step: Step = Step.MESSAGE
    acknowledged: bool = False
    last_sent_at: datetime | None = None

    @property
    def is_over(self) -> bool:
        return self.acknowledged or self.step.is_finished

    def is_due(self, now: datetime) -> bool:
        """Whether the next step should fire yet."""
        if self.is_over:
            return False
        if self.last_sent_at is None:
            return True
        return now - self.last_sent_at >= _WAIT[self.step]

    def alarm_has_run_its_course(self, now: datetime) -> bool:
        """True once the alarm has sounded for its full stretch.

        Separate from `is_due` because reaching GIVE_UP is what ends the
        sequence, and if that happened in the same tick as starting the alarm
        the alarm would ring for no time at all.
        """
        if self.step is not Step.GIVE_UP or self.last_sent_at is None:
            return False
        return now - self.last_sent_at >= _WAIT[Step.ALARM]

    def sent(self, now: datetime) -> Escalation:
        return replace(self, last_sent_at=now)

    def advanced(self) -> Escalation:
        if self.is_over:
            return self
        return replace(self, step=Step(self.step + 1))

    def acknowledge(self) -> Escalation:
        """Any reply counts. Making him find the right word is absurd at 06:00."""
        return replace(self, acknowledged=True)

    def describe(self) -> str:
        if self.acknowledged:
            return f"{self.key}: acknowledged at step {self.step.name.lower()}"
        if self.step.is_finished:
            return f"{self.key}: gave up after the alarm"
        return f"{self.key}: at {self.step.name.lower()}"


def wording(step: Step, title: str, body: str) -> tuple[str, str]:
    """What each step actually says. Escalating tone, not escalating length."""
    if step is Step.MESSAGE:
        return title, body
    if step is Step.INSIST:
        return f"{title} - still", f"{body}\n\nReply anything and I will stop."
    return f"{title} - alarm", "Sounding the alarm on your machine. Reply to stop."

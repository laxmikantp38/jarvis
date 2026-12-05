"""A scheduled trigger: the routine, held as data rather than code.

Every trigger is individually editable and disableable, because a routine is
the user's, not the program's.

`next_due_at` is persisted rather than recomputed by whoever happens to ask.
It has exactly one writer, the scheduler, and carries the schedule it was
derived from (AD-22). That is also what makes a double fire impossible across
a restart: the next due instant is a fact on disk, not an inference.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from aos.domain.scheduling.recurrence import Recurrence, following


class NotificationClass(StrEnum):
    """Determines channel, timing, and whether it may interrupt."""

    CRITICAL = "critical"
    IMPORTANT = "important"
    NORMAL = "normal"
    INFORMATIONAL = "informational"

    @property
    def may_interrupt(self) -> bool:
        return self is NotificationClass.CRITICAL

    @property
    def survives_downtime(self) -> bool:
        """Whether an occurrence missed while down is worth re-raising."""
        return self in {NotificationClass.CRITICAL, NotificationClass.IMPORTANT}


class Channel(StrEnum):
    """Where a firing alarm reaches the owner."""

    TELEGRAM = "telegram"
    TELEGRAM_VOICE = "telegram-voice"
    """Telegram, with the message also sent as a voice note."""
    IN_APP = "in-app"
    BEEP = "beep"
    """The desktop alarm sound on this machine."""


class Delivery(StrEnum):
    """How a Telegram alarm is said: typed, as a voice note, or as a call to his phone."""

    TEXT = "text"
    VOICE = "voice"
    """A voice note in the speaking member's voice, with the text as its caption."""
    CALL = "call"
    """A real Telegram call from the assistant's own account; a voice note when it cannot ring."""


class Kind(StrEnum):
    ALARM = "alarm"
    BRIEFING = "briefing"


@dataclass(frozen=True, slots=True)
class Trigger:
    key: str
    """Stable identifier, and the basis of the notification dedupe key (AD-23)."""

    title: str
    body: str
    recurrence: Recurrence
    notification_class: NotificationClass = NotificationClass.NORMAL
    enabled: bool = True
    last_fired_at: datetime | None = None
    next_due_at: datetime | None = None
    kind: Kind = Kind.ALARM
    channel: Channel = Channel.TELEGRAM
    snooze_until: datetime | None = None
    """Set by a snooze: the alarm sounds again at this instant, whatever its schedule says."""
    acknowledged_at: datetime | None = None
    """When the owner answered the latest firing; cleared by the next one."""
    deliver: Delivery = Delivery.TEXT

    def scheduled_from(self, now: datetime, zone: ZoneInfo) -> Trigger:
        """Give an unscheduled trigger its first due instant.

        A trigger created at 14:00 does not fire this morning's 06:00.
        """
        if self.next_due_at is not None:
            return self
        return replace(self, next_due_at=following(now, self.recurrence, zone))

    def is_due(self, now: datetime) -> bool:
        return self.enabled and self.next_due_at is not None and self.next_due_at <= now

    def snooze_due(self, now: datetime) -> bool:
        """A snoozed alarm whose pause is over and which nobody has answered."""
        return (
            self.enabled
            and self.snooze_until is not None
            and self.snooze_until <= now
            and self.acknowledged_at is None
        )

    def fired(self, now: datetime, zone: ZoneInfo) -> Trigger:
        """Record the fire and advance past it, so the same instant cannot repeat.

        A one-time alarm has nothing after it: `next_due_at` becomes None.
        """
        return replace(
            self,
            last_fired_at=now,
            next_due_at=following(now, self.recurrence, zone),
            snooze_until=None,
            acknowledged_at=None,
        )

    def snooze_fired(self, now: datetime) -> Trigger:
        """The snoozed alarm sounded again; its schedule is untouched."""
        return replace(self, last_fired_at=now, snooze_until=None)

    def rescheduled(self, now: datetime, zone: ZoneInfo) -> Trigger:
        """Advance without firing - used for occurrences missed while the machine was off."""
        return replace(self, next_due_at=following(now, self.recurrence, zone))

    def snoozed(self, now: datetime, minutes: int) -> Trigger:
        return replace(self, snooze_until=now + timedelta(minutes=minutes), acknowledged_at=None)

    def acknowledged(self, now: datetime) -> Trigger:
        return replace(self, acknowledged_at=now, snooze_until=None)

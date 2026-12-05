"""The tick: find what is due, hand it to the notifier, advance past it.

Knows nothing about channels (AD-11) and calls no model (AD-1), so its whole
behaviour is reproducible from a clock and a repository.

An alarm names its own channel: Telegram goes through the notifier (and a
critical one escalates), in-app only raises an `alarm.fired` event for the
interface, and beep sounds the desktop alarm. Every firing also raises the
event, whatever the channel, so the interface can show what rang.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from aos.app.scheduling.waking import Waking
from aos.domain.notification.spoken import ASSISTANT
from aos.domain.scheduling.trigger import Channel, Kind, Trigger
from aos.ports.notification import NotificationRequest, Notifier, dedupe_key
from aos.ports.persistence.triggers import TriggerRepository

log = logging.getLogger(__name__)

Announce = Callable[[str, dict[str, Any]], None]
"""(event type, data) - the event bus, as far as the scheduler needs it."""

MayFire = Callable[[Trigger], bool]
"""Whether this trigger may fire now; false during a global pause. It is left due, not dropped."""


@dataclass(frozen=True, slots=True)
class MissedOccurrence:
    key: str
    title: str
    due_at: datetime
    reraised: bool


class Scheduler:
    def __init__(  # noqa: PLR0913, PLR0917 - the collaborators, the last two optional
        self,
        triggers: TriggerRepository,
        notifier: Notifier,
        zone: ZoneInfo,
        waking: Waking | None = None,
        announce: Announce | None = None,
        may_fire: MayFire | None = None,
    ) -> None:
        self._triggers = triggers
        self._notifier = notifier
        self._zone = zone
        self._waking = waking
        self._announce = announce
        self._may_fire = may_fire
        self.lock = threading.RLock()
        """Held while a tick, a catch-up or an alarm edit reads and saves a trigger."""

    def prepare(self, now: datetime) -> None:
        """Give any unscheduled trigger its first due instant."""
        with self.lock:
            for trigger in self._triggers.all():
                scheduled = trigger.scheduled_from(now, self._zone)
                if scheduled != trigger:
                    self._triggers.save(scheduled)

    def catch_up(self, now: datetime) -> list[MissedOccurrence]:
        with self.lock:
            return self._catch_up(now)

    def _catch_up(self, now: datetime) -> list[MissedOccurrence]:
        """Handle occurrences that came due while the machine was off (FR-28).

        Anything important is re-raised as late; the merely informational is
        discarded rather than dumped on the user in a heap at breakfast.
        """
        missed: list[MissedOccurrence] = []
        for trigger in self._triggers.all():
            if not trigger.enabled or trigger.next_due_at is None:
                continue
            if trigger.next_due_at > now or not self._allowed(trigger):
                continue
            reraise = trigger.notification_class.survives_downtime
            if reraise:
                self._submit(trigger, trigger.next_due_at, late=True)
            missed.append(
                MissedOccurrence(
                    key=trigger.key,
                    title=trigger.title,
                    due_at=trigger.next_due_at,
                    reraised=reraise,
                )
            )
            advanced = (
                trigger.fired(now, self._zone) if reraise else trigger.rescheduled(now, self._zone)
            )
            self._triggers.save(advanced)
        return missed

    def tick(self, now: datetime) -> int:
        with self.lock:
            return self._tick(now)

    def _tick(self, now: datetime) -> int:
        """Fire everything due at this instant. Returns how many fired."""
        fired = 0
        for trigger in self._triggers.all():
            if (trigger.is_due(now) or trigger.snooze_due(now)) and not self._allowed(trigger):
                continue
            if trigger.is_due(now):
                assert trigger.next_due_at is not None  # noqa: S101 - guarded by is_due
                self._submit(trigger, trigger.next_due_at, late=False)
                self._triggers.save(trigger.fired(now, self._zone))
                fired += 1
            elif trigger.snooze_due(now):
                assert trigger.snooze_until is not None  # noqa: S101 - guarded by snooze_due
                self._submit(trigger, trigger.snooze_until, late=False)
                self._triggers.save(trigger.snooze_fired(now))
                fired += 1
        return fired

    def _allowed(self, trigger: Trigger) -> bool:
        return self._may_fire is None or self._may_fire(trigger)

    def _submit(self, trigger: Trigger, due_at: datetime, *, late: bool) -> None:
        self._raise_event(trigger, due_at, late=late)

        # A critical trigger escalates rather than being sent once, whatever its channel.
        # If the escalation takes it, it owns every message from here.
        if not late and self._waking is not None and self._waking.begin(trigger, due_at):
            return
        if trigger.channel is Channel.IN_APP:
            return  # the interface shows it; nothing is sent anywhere
        if trigger.channel is Channel.BEEP:
            if self._waking is not None:
                self._waking.ring(trigger.key)
                return
            log.warning(
                "no desktop alarm is available for %s; sending it as a message", trigger.key
            )

        self._notifier.submit(
            NotificationRequest(
                dedupe_key=dedupe_key(trigger.key, due_at),
                title=trigger.title,
                body=trigger.body,
                notification_class=trigger.notification_class,
                due_at=due_at,
                late=late,
                voice=trigger.channel is Channel.TELEGRAM_VOICE,
                alarm=trigger.kind is Kind.ALARM,
                deliver=trigger.deliver,
                # His routine is his personal assistant's to say.
                speaker=ASSISTANT,
            )
        )
        log.info(
            "trigger %s due at %s%s",
            trigger.key,
            due_at.isoformat(),
            " (late)" if late else "",
        )

    def _raise_event(self, trigger: Trigger, due_at: datetime, *, late: bool) -> None:
        if self._announce is None:
            return
        try:
            self._announce(
                "alarm.fired",
                {
                    "key": trigger.key,
                    "title": trigger.title,
                    "channel": trigger.channel.value,
                    "due_at": due_at.isoformat(),
                    "late": late,
                },
            )
        except Exception:  # an event is a courtesy; the alarm itself already went out
            log.warning("could not announce alarm %s", trigger.key, exc_info=True)

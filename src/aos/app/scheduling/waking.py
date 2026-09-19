"""The 06:00 problem: a notification that arrives is not a notification that works.

Only critical triggers escalate, and only one escalation runs at a time. Both
limits exist because the failure mode here is not missing a wake-up, it is a
system that makes noise often enough to be turned off - and a muted system
misses every wake-up after that.

Any inbound message stops it. Making him type a particular word at 06:00 is
absurd.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from aos.domain.notification.escalation import Escalation, wording
from aos.domain.scheduling.trigger import NotificationClass, Trigger
from aos.ports.notification import NotificationRequest, Notifier, dedupe_key

log = logging.getLogger(__name__)


class Alarm(Protocol):
    """What the escalation needs from an alarm, and nothing more."""

    @property
    def is_sounding(self) -> bool: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


@dataclass
class Waking:
    notifier: Notifier
    alarm: Alarm
    now: Callable[[], datetime]
    _active: Escalation | None = field(default=None, init=False)
    _pending: tuple[str, str] = field(default=("", ""), init=False)

    @property
    def active(self) -> Escalation | None:
        return self._active

    def begin(self, trigger: Trigger, due_at: datetime) -> bool:
        """Start escalating, if this is the kind of thing worth escalating."""
        if trigger.notification_class is not NotificationClass.CRITICAL:
            return False
        if self._active is not None and not self._active.is_over:
            log.info("already escalating %s; not starting %s", self._active.key, trigger.key)
            return False

        self._active = Escalation(key=dedupe_key(trigger.key, due_at), started_at=self.now())
        self._pending = (trigger.title, trigger.body)
        log.info("escalating %s", trigger.key)
        return True

    def tick(self) -> None:
        """Called on each scheduler tick. Sends the next step when it is due."""
        current = self._active
        if current is None:
            return

        now = self.now()
        if current.alarm_has_run_its_course(now) and self.alarm.is_sounding:
            self.alarm.stop()
            log.info("escalation %s finished without acknowledgement", current.key)
            return
        if current.is_over:
            return
        if not current.is_due(now):
            return

        title, body = wording(current.step, *self._pending)
        if current.step.makes_noise:
            self.alarm.start()
        else:
            self.notifier.submit(
                NotificationRequest(
                    dedupe_key=f"{current.key}:{current.step.name.lower()}",
                    title=title,
                    body=body,
                    notification_class=NotificationClass.CRITICAL,
                    due_at=now,
                )
            )

        # Advanced immediately, so the next tick handles the step after this
        # one. The alarm is stopped on a later tick rather than this one - the
        # whole point of the last step is that it lasts long enough to work.
        self._active = current.sent(now).advanced()

    def acknowledge(self) -> str | None:
        """Any inbound message calls this. Returns a line to say, or nothing.

        The alarm is stopped whenever it is sounding, even once the sequence
        has formally finished. Reaching the last step marks the escalation
        over, but the noise outlives it by design - and a reply that does not
        stop the noise is the exact failure this was built to avoid.
        """
        was_sounding = self.alarm.is_sounding
        if was_sounding:
            self.alarm.stop()

        current = self._active
        if current is not None and not current.is_over:
            self._active = current.acknowledge()
            log.info("escalation %s acknowledged", current.key)

        return "Alarm off. Good morning." if was_sounding else None

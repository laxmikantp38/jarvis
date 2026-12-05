"""The 06:00 problem: a notification that arrives is not a notification that works.

Only critical triggers escalate, and only one escalation runs at a time. Both
limits exist because the failure mode here is not missing a wake-up, it is a
system that makes noise often enough to be turned off - and a muted system
misses every wake-up after that.

Any inbound message stops it. Making him type a particular word at 06:00 is
absurd.
"""

from __future__ import annotations

import functools
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from aos.domain.notification.escalation import Escalation, Step, wording
from aos.domain.notification.spoken import ASSISTANT
from aos.domain.scheduling.trigger import Delivery, NotificationClass, Trigger
from aos.ports.notification import NotificationRequest, Notifier, dedupe_key

log = logging.getLogger(__name__)

RING_SECONDS = 120
"""How long a plain desktop beep sounds before it stops by itself."""


class Alarm(Protocol):
    """What the escalation needs from an alarm, and nothing more."""

    @property
    def is_sounding(self) -> bool: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...


def _locked[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(method)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with args[0]._lock:  # type: ignore[attr-defined]
            return method(*args, **kwargs)

    return run


@dataclass
class Waking:
    notifier: Notifier
    alarm: Alarm
    now: Callable[[], datetime]
    _active: Escalation | None = field(default=None, init=False)
    _pending: tuple[str, str] = field(default=("", ""), init=False)
    _deliver: Delivery = field(default=Delivery.TEXT, init=False)
    """How the first step is said: the alarm's own choice (a voice note or a call)."""
    _rang_at: datetime | None = field(default=None, init=False)
    _active_owner: str = field(default="", init=False)
    """Key of the trigger the running escalation belongs to."""
    _ring_owner: str = field(default="", init=False)
    """Key of the alarm whose plain beep is sounding; empty when no beep owns the sound."""

    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)
    """Held for every change of state; never while a message is being sent."""

    @property
    def active(self) -> Escalation | None:
        return self._active

    @_locked
    def begin(self, trigger: Trigger, due_at: datetime) -> bool:
        """Start escalating, if this is the kind of thing worth escalating."""
        if trigger.notification_class is not NotificationClass.CRITICAL:
            return False
        if self._active is not None and not self._active.is_over:
            log.info("already escalating %s; not starting %s", self._active.key, trigger.key)
            return False

        self._active = Escalation(key=dedupe_key(trigger.key, due_at), started_at=self.now())
        self._pending = (trigger.title, trigger.body)
        self._deliver = trigger.deliver
        self._active_owner = trigger.key
        log.info("escalating %s", trigger.key)
        return True

    @_locked
    def ring(self, key: str) -> None:
        """A plain desktop beep with no messages: the "beep" channel of an alarm.

        If something is already sounding (another beep or an escalation) it keeps the sound:
        two alarms cannot both own one noise, and the first owner's rules still apply.
        """
        if self.alarm.is_sounding:
            log.info("already sounding; not starting a beep for %s", key)
            return
        self._rang_at = self.now()
        self._ring_owner = key
        self.alarm.start()
        log.info("desktop beep started for %s", key)

    @_locked
    def silence(self, key: str) -> bool:
        """Stop only what belongs to this alarm: its beep, or its own escalation and sound.

        Another alarm's escalation or beep is left exactly as it was. Returns whether
        anything of this alarm's was running.
        """
        found = False
        if self._ring_owner == key:
            found = True
            self._ring_owner = ""
            self._rang_at = None
            if self.alarm.is_sounding:
                self.alarm.stop()
        current = self._active
        if self._active_owner == key:
            if current is not None and not current.is_over:
                self._active = current.acknowledge()
                found = True
            if self.alarm.is_sounding and not self._ring_owner:
                self.alarm.stop()
                found = True
        return found

    def tick(self) -> None:
        """Called on each scheduler tick. Sends the next step when it is due."""
        with self._lock:
            outgoing = self._step()
        if outgoing is not None:  # sent after the lock is let go: a channel may be slow
            self.notifier.submit(outgoing)

    def _step(self) -> NotificationRequest | None:
        if self._rang_at is not None and self.now() - self._rang_at >= timedelta(
            seconds=RING_SECONDS
        ):
            self._rang_at = None
            owner, self._ring_owner = self._ring_owner, ""
            if owner and self.alarm.is_sounding:  # only a beep this alarm started
                self.alarm.stop()
        current = self._active
        if current is None:
            return None

        now = self.now()
        if (
            current.alarm_has_run_its_course(now)
            and self.alarm.is_sounding
            and not self._ring_owner
        ):
            self.alarm.stop()
            log.info("escalation %s finished without acknowledgement", current.key)
            return None
        if current.is_over:
            return None
        if not current.is_due(now):
            return None

        title, body = wording(current.step, *self._pending)
        outgoing: NotificationRequest | None = None
        if current.step.makes_noise:
            # The escalation takes over the sound, so a beep's own timeout must not cut it.
            self._ring_owner = ""
            self._rang_at = None
            self.alarm.start()
        else:
            outgoing = NotificationRequest(
                dedupe_key=f"{current.key}:{current.step.name.lower()}",
                title=title,
                body=body,
                notification_class=NotificationClass.CRITICAL,
                due_at=now,
                alarm=True,
                deliver=self._deliver if current.step is Step.MESSAGE else Delivery.TEXT,
                speaker=ASSISTANT,
            )

        # Advanced immediately, so the next tick handles the step after this
        # one. The alarm is stopped on a later tick rather than this one - the
        # whole point of the last step is that it lasts long enough to work.
        self._active = current.sent(now).advanced()
        return outgoing

    @_locked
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
        self._rang_at = None
        self._ring_owner = ""

        current = self._active
        if current is not None and not current.is_over:
            self._active = current.acknowledge()
            log.info("escalation %s acknowledged", current.key)

        return "Alarm off. Good morning." if was_sounding else None

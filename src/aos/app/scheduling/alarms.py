"""Alarms the owner makes and edits, held as triggers.

The scheduler already fires triggers and the escalation already handles the critical
ones; this is the part that turns a form into a trigger (and back into something the
page can show), and that records a snooze or an acknowledgement. It validates
everything a person can get wrong - a time that has passed, a day that does not
exist - and says so in a sentence.
"""

from __future__ import annotations

import functools
import logging
import threading
import uuid
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from aos.app.scheduling.routine import default_routine
from aos.app.scheduling.scheduler import Announce
from aos.app.scheduling.waking import Waking
from aos.domain.scheduling.recurrence import EVERY_DAY, WEEKDAYS, Recurrence, following
from aos.domain.scheduling.trigger import Channel, Delivery, Kind, NotificationClass, Trigger
from aos.ports.persistence.triggers import TriggerRepository

log = logging.getLogger(__name__)

SNOOZE_MINUTES = (10, 30)
RINGING_WINDOW = timedelta(hours=1)
"""How long after it went off an unanswered alarm still counts as ringing."""
MAX_TITLE = 200
MAX_BODY = 2000
SCHEDULES = ("once", "daily", "weekdays", "weekly", "monthly")


class AlarmError(ValueError):
    """A sentence the owner can act on."""


@dataclass(frozen=True, slots=True)
class Form:
    title: str
    body: str
    recurrence: Recurrence
    channel: Channel
    critical: bool
    kind: Kind
    enabled: bool
    deliver: Delivery | None = None
    """Typed, a voice note or a call; None when the form did not say (an edit keeps its own)."""


def _time_of(value: object) -> time:
    text = str(value or "").strip()
    try:
        moment = time.fromisoformat(text)
    except ValueError as bad:
        msg = "Give the time as hours and minutes, like 06:30."
        raise AlarmError(msg) from bad
    if moment.tzinfo is not None:
        msg = "Give a plain local time like 06:30, without a time zone or offset."
        raise AlarmError(msg)
    return moment.replace(second=0, microsecond=0)


def flag(value: object, name: str, *, default: bool) -> bool:
    """A real boolean, or the words true and false; anything else is a mistake, not a yes."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
        return value.strip().lower() == "true"
    msg = f"{name} must be true or false."
    raise AlarmError(msg)


def _days_of(body: Mapping[str, Any]) -> frozenset[int]:
    raw = body.get("days")
    if raw is None and body.get("day") is not None:
        raw = [body.get("day")]
    try:
        days = frozenset(int(d) for d in (raw if isinstance(raw, list) else []))
    except (TypeError, ValueError) as bad:
        msg = "Days must be numbers from 0 (Monday) to 6 (Sunday)."
        raise AlarmError(msg) from bad
    if not days or not days <= EVERY_DAY:
        msg = "Choose at least one day of the week."
        raise AlarmError(msg)
    return days


def _recurrence_of(body: Mapping[str, Any]) -> Recurrence:
    schedule = str(body.get("schedule") or "").strip().lower()
    if schedule not in SCHEDULES:
        msg = f"Choose how it repeats: {', '.join(SCHEDULES)}."
        raise AlarmError(msg)
    at = _time_of(body.get("time"))
    if schedule == "once":
        try:
            on = date.fromisoformat(str(body.get("date") or "").strip())
        except ValueError as bad:
            msg = "Choose the date it should go off."
            raise AlarmError(msg) from bad
        return Recurrence(at=at, on=on)
    if schedule == "monthly":
        try:
            day = int(body.get("month_day"))  # type: ignore[arg-type]
        except (TypeError, ValueError) as bad:
            msg = "Choose the day of the month, from 1 to 31."
            raise AlarmError(msg) from bad
        if not 1 <= day <= 31:  # noqa: PLR2004 - calendar days
            msg = "The day of the month must be between 1 and 31."
            raise AlarmError(msg)
        return Recurrence(at=at, month_day=day)
    if schedule == "weekly":
        return Recurrence(at=at, days=_days_of(body))
    return Recurrence(at=at, days=WEEKDAYS if schedule == "weekdays" else EVERY_DAY)


def parse_form(body: Mapping[str, Any]) -> Form:
    title = str(body.get("title") or "").strip()
    if not title:
        msg = "Give the alarm a title."
        raise AlarmError(msg)
    if len(title) > MAX_TITLE:
        msg = f"Keep the title under {MAX_TITLE} characters."
        raise AlarmError(msg)
    try:
        channel = Channel(str(body.get("channel") or Channel.TELEGRAM.value).strip().lower())
    except ValueError as bad:
        msg = "Choose where it should reach you: telegram, telegram-voice, in-app or beep."
        raise AlarmError(msg) from bad
    try:
        kind = Kind(str(body.get("kind") or Kind.ALARM.value).strip().lower())
    except ValueError as bad:
        msg = "The kind must be alarm or briefing."
        raise AlarmError(msg) from bad
    return Form(
        deliver=delivery_of(body.get("deliver")),
        title=title,
        body=str(body.get("body") or title).strip()[:MAX_BODY],
        recurrence=_recurrence_of(body),
        channel=channel,
        critical=flag(body.get("critical"), "critical", default=False),
        kind=kind,
        enabled=flag(body.get("enabled"), "enabled", default=True),
    )


def delivery_of(value: object) -> Delivery | None:
    """text, voice or call; None when not given."""
    if value is None or not str(value).strip():
        return None
    try:
        return Delivery(str(value).strip().lower())
    except ValueError as bad:
        msg = "Choose how it is said: text, voice (a voice note) or call."
        raise AlarmError(msg) from bad


def _locked[**P, R](work: Callable[P, R]) -> Callable[P, R]:
    """Run an edit under the scheduler's lock, so a tick cannot save a stale copy over it."""

    @functools.wraps(work)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        service = args[0]
        with service._lock:  # type: ignore[attr-defined]
            return work(*args, **kwargs)

    return run


class AlarmService:
    def __init__(  # noqa: PLR0913, PLR0917 - the pieces an alarm edit needs, all injected
        self,
        triggers: TriggerRepository,
        zone: ZoneInfo,
        now: Callable[[], datetime],
        waking: Waking | None = None,
        announce: Announce | None = None,
        lock: AbstractContextManager[Any] | None = None,
    ) -> None:
        self._lock = lock if lock is not None else threading.RLock()
        self._triggers = triggers
        self._zone = zone
        self._now = now
        self._waking = waking
        self._announce = announce
        self._seeded = frozenset(t.key for t in default_routine())

    # --- reading -----------------------------------------------------------

    def all(self) -> list[Trigger]:
        """Soonest first; those with nothing more due go last."""
        epoch = datetime.fromtimestamp(0, tz=self._zone)
        return sorted(
            self._triggers.all(),
            key=lambda t: (t.next_due_at is None, t.next_due_at or epoch, t.title),
        )

    def view(self, trigger: Trigger) -> dict[str, Any]:
        now = self._now()
        rule = trigger.recurrence
        return {
            "key": trigger.key,
            "title": trigger.title,
            "body": trigger.body,
            "kind": trigger.kind.value,
            "channel": trigger.channel.value,
            "deliver": trigger.deliver.value,
            "critical": trigger.notification_class is NotificationClass.CRITICAL,
            "enabled": trigger.enabled,
            "seeded": trigger.key in self._seeded,
            "schedule": {
                "type": rule.kind,
                "time": rule.at.strftime("%H:%M"),
                "date": rule.on.isoformat() if rule.on else "",
                "days": sorted(rule.days),
                "month_day": rule.month_day,
            },
            "describe": rule.describe(),
            "next_due_at": _iso(trigger.next_due_at),
            "next_local": self._local(trigger.next_due_at),
            "last_fired_at": _iso(trigger.last_fired_at),
            "last_local": self._local(trigger.last_fired_at),
            "snooze_until": _iso(trigger.snooze_until),
            "acknowledged_at": _iso(trigger.acknowledged_at),
            "ringing": self.is_ringing(trigger, now),
            "state": self._state(trigger, now),
        }

    def is_ringing(self, trigger: Trigger, now: datetime) -> bool:
        return (
            trigger.kind is Kind.ALARM
            and trigger.last_fired_at is not None
            and trigger.acknowledged_at is None
            and trigger.snooze_until is None
            and now - trigger.last_fired_at < RINGING_WINDOW
        )

    def _state(self, trigger: Trigger, now: datetime) -> str:
        if not trigger.enabled:
            return "off"
        if self.is_ringing(trigger, now):
            return "ringing"
        if trigger.snooze_until is not None:
            return "snoozed"
        return "scheduled" if trigger.next_due_at is not None else "done"

    def _local(self, moment: datetime | None) -> str:
        if moment is None:
            return ""
        local = moment.astimezone(self._zone)
        return f"{local:%a} {local.day} {local:%b}, {local:%H:%M}"

    # --- changing ----------------------------------------------------------

    @_locked
    def create(self, body: Mapping[str, Any]) -> Trigger:
        form = parse_form(body)
        trigger = Trigger(
            key=f"alarm-{uuid.uuid4().hex[:8]}",
            title=form.title,
            body=form.body,
            recurrence=form.recurrence,
            notification_class=_class_of(form.critical, None),
            enabled=form.enabled,
            kind=form.kind,
            channel=form.channel,
            deliver=form.deliver or Delivery.TEXT,
        )
        trigger = self._scheduled(trigger, self._now(), strict=True)
        self._triggers.save(trigger)
        self._changed(trigger, "created")
        return trigger

    @_locked
    def update(self, key: str, body: Mapping[str, Any]) -> Trigger:
        """Edit. What was answered stays answered; the time is only checked if it changed."""
        current = self._get(key)
        form = parse_form(body)
        changed = form.recurrence != current.recurrence
        trigger = replace(
            current,
            title=form.title,
            body=form.body,
            recurrence=form.recurrence,
            notification_class=_class_of(form.critical, current.notification_class),
            enabled=form.enabled,
            kind=form.kind,
            channel=form.channel,
            deliver=form.deliver or current.deliver,
        )
        if current.enabled != form.enabled:
            trigger = self._toggled(trigger, form.enabled)
        if changed or (form.enabled and not current.enabled):
            trigger = self._scheduled(trigger, self._now(), strict=changed)
        self._triggers.save(trigger)
        self._changed(trigger, "edited")
        return trigger

    @_locked
    def set_enabled(self, key: str, enabled: bool) -> Trigger:
        current = self._get(key)
        if current.enabled == enabled:
            return current
        trigger = self._toggled(replace(current, enabled=enabled), enabled)
        if enabled:
            trigger = self._scheduled(trigger, self._now(), strict=False)
        self._triggers.save(trigger)
        self._changed(trigger, "turned on" if enabled else "turned off")
        return trigger

    @_locked
    def delete(self, key: str) -> None:
        if key in self._seeded:
            msg = (
                "This one is part of the starting routine, so it would come back on restart. "
                "Turn it off instead."
            )
            raise AlarmError(msg)
        self._get(key)
        self._silence(key)
        self._triggers.delete(key)
        if self._announce:
            self._announce("alarm.changed", {"key": key, "what": "deleted"})

    @_locked
    def snooze(self, key: str, minutes: int) -> Trigger:
        if minutes not in SNOOZE_MINUTES:
            msg = f"Snooze for {' or '.join(str(m) for m in SNOOZE_MINUTES)} minutes."
            raise AlarmError(msg)
        now = self._now()
        current = self._ringing(key, now)
        trigger = current.snoozed(now, minutes)
        self._triggers.save(trigger)
        self._silence(key)
        if self._announce:
            self._announce(
                "alarm.snoozed",
                {"key": key, "title": trigger.title, "minutes": minutes},
            )
        return trigger

    @_locked
    def acknowledge(self, key: str) -> Trigger:
        now = self._now()
        trigger = self._ringing(key, now).acknowledged(now)
        self._triggers.save(trigger)
        self._silence(key)
        if self._announce:
            self._announce("alarm.acknowledged", {"key": key, "title": trigger.title})
        return trigger

    # --- internals ---------------------------------------------------------

    def _get(self, key: str) -> Trigger:
        found = self._triggers.get(key)
        if found is None:
            msg = "There is no such alarm."
            raise LookupError(msg)
        return found

    def _ringing(self, key: str, now: datetime) -> Trigger:
        found = self._get(key)
        if not self.is_ringing(found, now):
            msg = "That alarm is not ringing, so there is nothing to answer."
            raise AlarmError(msg)
        return found

    def _toggled(self, trigger: Trigger, enabled: bool) -> Trigger:
        """Turning one on or off drops a pending snooze and silences it if it was ringing."""
        if not enabled:
            self._silence(trigger.key)
        return replace(trigger, snooze_until=None)

    def _scheduled(self, trigger: Trigger, now: datetime, *, strict: bool) -> Trigger:
        """Give it its next due instant; `strict` refuses a one-time alarm that cannot go off."""
        upcoming = following(now, trigger.recurrence, self._zone)
        if upcoming is None and trigger.enabled and strict and trigger.recurrence.is_one_time:
            msg = "That time has already passed. Choose a time ahead of now."
            raise AlarmError(msg)
        return replace(trigger, next_due_at=upcoming)

    def _silence(self, key: str) -> None:
        """Quiet this alarm's own sound or escalation; any other alarm keeps ringing."""
        if self._waking is not None:
            self._waking.silence(key)

    def _changed(self, trigger: Trigger, what: str) -> None:
        if self._announce:
            self._announce(
                "alarm.changed", {"key": trigger.key, "title": trigger.title, "what": what}
            )


def _class_of(critical: bool, existing: NotificationClass | None) -> NotificationClass:
    """Critical when asked; otherwise important, unless it already was something milder."""
    if critical:
        return NotificationClass.CRITICAL
    if existing is not None and existing is not NotificationClass.CRITICAL:
        return existing
    return NotificationClass.IMPORTANT


def _iso(moment: datetime | None) -> str:
    return moment.isoformat().replace("+00:00", "Z") if moment else ""

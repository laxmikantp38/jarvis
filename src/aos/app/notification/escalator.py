"""Driving the escalation of important items on the scheduler's tick (no thread of its own).

Each tick it:
- notices important items that now wait on the owner (approvals at L2 or higher, flagged jobs
  once they finish) and starts their timeline, the item itself counting as reminder 1;
- stops any item he has dealt with (approved, declined, expired, cancelled);
- sends what `escalation.plan` says is due: one shared reminder, or one shared call.

It stops the moment he acts: a decision (seen on the next tick, or told at once by `stop`), a
reply to a reminder (`replied`), or an answered call, after which one text lists what is still
waiting. It never decides anything for him.

The rules it obeys: the global switch (the host does not tick it while switched off, and it
carries on from the same step after), quiet hours and modes (only critical items move; the rest
wait), and the call desk's limits (a call it will not place becomes a voice note there, and the
step still counts). Every step is logged as `notify.escalation`.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Protocol

from aos.app.notification.escalation import (
    APPROVAL,
    EXHAUSTED,
    KINDS,
    Escalation,
    Item,
    Plan,
    Rules,
    call_words,
    plan,
    reminder_text,
    still_waiting_text,
)
from aos.domain.scheduling.trigger import Delivery, NotificationClass
from aos.ports.caller import CallOutcome, CallResult
from aos.ports.notification import NotificationRequest

log = logging.getLogger(__name__)

SPEAKER = "assistant"
"""Her voice says the reminders and the calls."""
KEEP_STOPPED = timedelta(days=30)
EVENT = "notify.escalation"

Look = Callable[[str, str], Item]
"""(kind, id) -> the item as it stands now."""
Waiting = Callable[[], Sequence[tuple[str, str, datetime]]]
"""Important items waiting on him right now, as (kind, id, since): the approvals at L2+."""
Announce = Callable[[str, dict[str, Any]], None]
TalkAs = Callable[
    [str, NotificationRequest, str, Sequence[str], Callable[[CallResult | None], None]], bool
]
"""(member, request, words, approval ids, on_result) -> placed: a live call as that member."""


class EscalationStore(Protocol):
    def get(self, item_kind: str, item_id: str) -> Escalation | None: ...

    def save(self, escalation: Escalation) -> None: ...

    def active(self) -> list[Escalation]: ...

    def prune(self, before: datetime) -> int: ...


class Outbox(Protocol):
    """The notifier, as far as an escalation needs it."""

    def send_now(self, request: NotificationRequest) -> None: ...

    def call_now(
        self,
        request: NotificationRequest,
        words: str,
        on_result: Callable[[CallResult | None], None],
    ) -> bool: ...

    def blocked_now(self, request: NotificationRequest) -> str: ...


class Escalator:
    def __init__(  # noqa: PLR0913 - the collaborators it needs, the last ones optional
        self,
        store: EscalationStore,
        look: Look,
        outbox: Outbox,
        now: Callable[[], datetime],
        rules: Rules | None = None,
        *,
        waiting: Waiting | None = None,
        announce: Announce | None = None,
    ) -> None:
        self._store = store
        self._look = look
        self._outbox = outbox
        self._now = now
        self._rules = rules or Rules()
        self._waiting = waiting
        self._announce = announce
        self._lock = threading.Lock()
        """One change to the stored steps at a time: the tick, a reply and a call's answer."""
        self._last_call_at: datetime | None = None
        self._pruned = ""
        self.talk_as: TalkAs | None = None
        """Set once the voice is wired: a call about one member's own items is that member's."""

    @property
    def rules(self) -> Rules:
        return self._rules

    # --- starting and stopping -------------------------------------------------------------

    def flag(self, item_kind: str, item_id: str, *, critical: bool = False) -> Escalation:
        """Mark an item important (the owner or an employee); it escalates once it waits on him."""
        if item_kind not in KINDS:
            msg = f"only {' or '.join(KINDS)} can be flagged important, not {item_kind!r}"
            raise ValueError(msg)
        with self._lock:
            found = self._store.get(item_kind, item_id)
            if found is not None and found.active:
                flagged = replace(found, critical=found.critical or critical)
            else:
                flagged = Escalation(item_kind, item_id, self._now(), critical=critical)
            self._store.save(flagged)
        self._log(flagged, "flagged important")
        return flagged

    def stop(self, item_kind: str, item_id: str, reason: str) -> bool:
        """He dealt with it (or dismissed it): nothing more goes. False if nothing was running."""
        with self._lock:
            found = self._store.get(item_kind, item_id)
            if found is None or not found.active:
                return False
            stopped = found.stopped(reason)
            self._store.save(stopped)
        self._log(stopped, f"stopped: {reason}")
        return True

    def replied(self, text: str) -> int:
        """A message that answers one of the reminders (or the card) stops that item."""
        if not text:
            return 0
        try:
            with self._lock:
                hits = [e for e in self._store.active() if e.step > 0 and e.item_id in text]
                for escalation in hits:
                    self._store.save(escalation.stopped("replied"))
        except Exception:  # runs before his message is handled: it must never block that
            log.exception("could not check a reply against the escalations")
            return 0
        for escalation in hits:
            self._log(escalation, "stopped: replied")
        return len(hits)

    def active(self) -> list[tuple[Escalation, Item]]:
        """What is escalating now, with each item as it stands (for the interface)."""
        return [(e, self._look(e.item_kind, e.item_id)) for e in self._store.active()]

    # --- the tick ----------------------------------------------------------------------------

    def tick(self, now: datetime | None = None) -> Plan:
        """Start, stop and send whatever is due. Never raises into the scheduler's loop."""
        if not self._rules.enabled:
            return Plan()
        moment = now or self._now()
        try:
            return self._tick(moment)
        except Exception:
            log.exception("the escalation tick failed")
            return Plan()

    def _tick(self, now: datetime) -> Plan:
        with self._lock:
            self._notice_waiting(now)
            items = self._refresh(now)
            quiet = bool(self._outbox.blocked_now(self._request(now, "", "", critical=False)))
            if quiet and self._outbox.blocked_now(self._request(now, "", "", critical=True)):
                return Plan()  # switched off: even a critical item waits
            todo = plan(
                [escalation for escalation, _ in items.values()],
                now,
                self._rules,
                quiet=quiet,
                last_call_at=self._last_call_at,
            )
            advanced = {e.key: e.advanced(now, self._rules) for e in (*todo.remind, *todo.call)}
            for escalation in advanced.values():
                self._store.save(escalation)
            if todo.call:
                self._last_call_at = now
        self._prune_if_due(now)
        if todo.remind:
            self._remind(todo, items, advanced, now)
        if todo.call:
            self._call(todo.call, items, advanced, now)
        return todo

    def _notice_waiting(self, now: datetime) -> None:
        """Start a timeline for any important item waiting on him that has none yet."""
        for kind, item_id, since in self._waiting() if self._waiting else ():
            if self._store.get(kind, item_id) is None:
                self._store.save(Escalation(kind, item_id, min(since, now)))

    def _refresh(self, now: datetime) -> dict[str, tuple[Escalation, Item]]:
        """Each live escalation with its item; the closed are stopped and flagged ones begun."""
        live: dict[str, tuple[Escalation, Item]] = {}
        for escalation in self._store.active():
            item = self._look(escalation.item_kind, escalation.item_id)
            if item.closed:
                stopped = escalation.stopped(item.closed)
                self._store.save(stopped)
                self._log(stopped, f"stopped: {item.closed}")
                continue
            current = escalation
            if escalation.armed:
                if item.ready_at is None:
                    continue  # the work is still running
                current = escalation.begun(item.ready_at, self._rules)
                self._store.save(current)
                self._log(current, "started (reminder 1 is the item itself)")
            if current.active:
                live[current.key] = (current, item)
        return live

    # --- sending -----------------------------------------------------------------------------

    def _remind(
        self,
        todo: Plan,
        items: dict[str, tuple[Escalation, Item]],
        advanced: dict[str, Escalation],
        now: datetime,
    ) -> None:
        lines = [_line(e, items[e.key][1]) for e in todo.remind]
        title, body = reminder_text(lines)
        critical = any(e.critical for e in todo.remind)
        request = self._request(now, title, body, critical=critical, key="remind")
        asked = tuple(e.item_id for e in todo.remind if e.item_kind == APPROVAL)
        request = replace(request, approvals=asked)
        if todo.voice:
            request = _with(request, deliver=Delivery.VOICE)
        self._outbox.send_now(request)
        what = "voice reminder sent" if todo.voice else "reminder sent"
        for escalation in todo.remind:
            self._log(advanced[escalation.key], what)

    def _call(
        self,
        calling: Sequence[Escalation],
        items: dict[str, tuple[Escalation, Item]],
        advanced: dict[str, Escalation],
        now: datetime,
    ) -> None:
        keys = tuple(e.key for e in calling)
        titles = [items[e.key][1].title for e in calling]
        lines = [_line(e, items[e.key][1]) for e in calling]
        title, body = reminder_text(lines)
        critical = any(e.critical for e in calling)
        request = self._request(now, title, body, critical=critical, key="call")
        request = _with(request, deliver=Delivery.CALL)
        for escalation in calling:
            self._log(advanced[escalation.key], "calling")
        member = _shared_member([items[e.key][1] for e in calling])
        answer = lambda r: self._answer(keys, r)  # noqa: E731
        if member and self.talk_as is not None:
            asked = tuple(e.item_id for e in calling if e.item_kind == APPROVAL)
            as_member = replace(request, speaker=member)
            placed = self.talk_as(member, as_member, call_words(titles), asked, answer)
        else:
            placed = self._outbox.call_now(request, call_words(titles), answer)
        if not placed:  # no call desk at all: the voice note is the call
            for escalation in calling:
                self._log(advanced[escalation.key], "call not placed: no call desk")
            self._outbox.send_now(_with(request, deliver=Delivery.VOICE))
        for escalation in advanced.values():
            if escalation.stopped_reason == EXHAUSTED and escalation.key in keys:
                self._log(escalation, "escalation exhausted")

    def _answer(self, keys: Sequence[str], result: CallResult | None) -> None:
        """How the shared call went; answered stops every item on it, with one last text."""
        try:
            self._answered(keys, result)
        except Exception:  # runs on the call's thread: a failure here must not lose the log
            log.exception("could not settle a call's answer")

    def _answered(self, keys: Sequence[str], result: CallResult | None) -> None:
        outcome = "not placed" if result is None else result.outcome.value
        with self._lock:
            found = [self._store.get(*key.split(":", 1)) for key in keys]
            escalations = [e for e in found if e is not None]
            if result is None or result.outcome is not CallOutcome.ANSWERED:
                for escalation in escalations:
                    self._log(escalation, f"call {outcome}")
                return
            seen = []
            for escalation in escalations:
                settled = escalation
                if escalation.active or escalation.stopped_reason == EXHAUSTED:
                    settled = escalation.stopped("answered")
                    self._store.save(settled)
                seen.append(settled)
        lines = []
        for escalation in seen:
            self._log(escalation, "call answered: no more calls")
            item = self._look(escalation.item_kind, escalation.item_id)
            if not item.closed:
                lines.append(_line(escalation, item))
        title, body = still_waiting_text(lines)
        self._outbox.send_now(self._request(self._now(), title, body, critical=False, key="seen"))

    # --- helpers -----------------------------------------------------------------------------

    def _request(
        self, now: datetime, title: str, body: str, *, critical: bool, key: str = "check"
    ) -> NotificationRequest:
        return NotificationRequest(
            dedupe_key=f"escalation:{key}:{now.isoformat()}",
            title=title,
            body=body,
            notification_class=(
                NotificationClass.CRITICAL if critical else NotificationClass.IMPORTANT
            ),
            due_at=now,
            speaker=SPEAKER,
        )

    def _prune_if_due(self, now: datetime) -> None:
        today = f"{now:%Y-%m-%d}"
        if self._pruned == today:
            return
        self._pruned = today
        try:
            removed = self._store.prune(now - KEEP_STOPPED)
            if removed:
                log.info("pruned %d old escalations", removed)
        except Exception:  # retried tomorrow
            log.warning("pruning old escalations failed", exc_info=True)

    def _log(self, escalation: Escalation, outcome: str) -> None:
        log.info("escalation %s step %d: %s", escalation.key, escalation.step, outcome)
        if self._announce is None:
            return
        item = escalation.key
        try:
            self._announce(
                EVENT,
                {
                    "title": f"Escalation {outcome}: {item}",
                    "item": item,
                    "kind": escalation.item_kind,
                    "step": str(escalation.step),
                    "outcome": outcome,
                },
            )
        except Exception:  # the log is a courtesy; the step itself already happened
            log.warning("could not log %s", EVENT, exc_info=True)


def _line(escalation: Escalation, item: Item) -> str:
    """One item in a message: its title and the id a reply is matched by."""
    label = "job" if escalation.item_kind == "job" else "id"
    return f"{item.title or escalation.key} ({label} {escalation.item_id})"


def _shared_member(items: Sequence[Item]) -> str:
    """The one member all these items belong to; empty when they are mixed or the assistant's."""
    members = {item.member for item in items}
    return members.pop() if len(members) == 1 else ""


def _with(request: NotificationRequest, *, deliver: Delivery) -> NotificationRequest:
    return replace(request, dedupe_key=f"{request.dedupe_key}:{deliver.value}", deliver=deliver)

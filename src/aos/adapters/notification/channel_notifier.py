"""Delivery across channels: policy first, then the wire.

The scheduler hands over a request and stops caring. Classification, quiet
hours, the daily budget, ordering and failure handling all live here (AD-11).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Protocol
from zoneinfo import ZoneInfo

from aos.domain.context.mode import Context, may_interrupt, suppressed_in
from aos.domain.notification.policy import NotificationPolicy, Verdict
from aos.domain.scheduling.trigger import Delivery, NotificationClass
from aos.ports.channel import Channel, OutboundMessage
from aos.ports.notification import NotificationRequest

if TYPE_CHECKING:
    from aos.adapters.notification.voice_delivery import Answer, CallDesk, VoiceCourier
    from aos.ports.caller import StartTalk

log = logging.getLogger(__name__)

SWITCHED_OFF_CAP = 20
"""How many held messages go out one by one when switched on; the rest become one line."""
SUMMARY_NAMES = 30
FROM_ACCOUNT = frozenset({NotificationClass.IMPORTANT, NotificationClass.CRITICAL})
"""What goes from the assistant's own account when there is one: important and critical
messages, which include every escalation reminder. The rest stay with the bot."""


@dataclass
class Tally:
    """What today cost the user, in interruptions."""

    day: date
    delivered: int = 0
    suppressed_duplicate: int = 0
    deferred: int = 0
    batched: int = 0
    failed: int = 0

    def roll_over(self, today: date) -> Tally:
        return self if self.day == today else Tally(day=today)


@dataclass(frozen=True, slots=True)
class Held:
    request: NotificationRequest
    release_at: datetime
    reason: str


class ModeGate(Protocol):
    """Only what the notifier needs, so it does not depend on the whole app."""

    def current(self) -> Context: ...

    def next_change(self) -> datetime: ...


class ChannelNotifier:
    def __init__(  # noqa: PLR0913 - the collaborators it needs, the last two optional
        self,
        channels: list[Channel],
        policy: NotificationPolicy,
        zone: ZoneInfo,
        now: Callable[[], datetime],
        *,
        modes: ModeGate | None = None,
        workspace_name: Callable[[str], str] | None = None,
        switched_off: Callable[[NotificationRequest], bool] | None = None,
        voice: VoiceCourier | None = None,
        calls: CallDesk | None = None,
        account: Channel | None = None,
        standby: Callable[[], str | None] = lambda: None,
    ) -> None:
        if not channels:
            msg = "a notifier with no channel would deliver nothing, silently"
            raise ValueError(msg)
        self._channels = channels
        self._policy = policy
        self._modes = modes
        self._workspace_name = workspace_name
        self._switched_off = switched_off
        """Whether the global switch holds this request back (off, or on its way off)."""
        self._off_held: list[NotificationRequest] = []
        self._voice = voice
        """Says a voice or call reminder as a voice note; None sends such reminders as text."""
        self._calls = calls
        """Rings him for a call reminder; None makes every call a voice note."""
        self._account = account
        """`[telegram] sender = "account"`: important messages go from it, the bot behind it."""
        self._standby = standby
        """Why only the main computer may reach him now; None on that one. The channels have
        their own gate; a call does not go through them."""
        self._zone = zone
        self._now = now
        self._delivered: set[str] = set()
        self._held: list[Held] = []
        self._batched: list[NotificationRequest] = []
        self._lock = threading.Lock()
        """Guards the held and batched lists across threads; never held while sending."""
        self._tally = Tally(day=now().astimezone(zone).date())

    # --- intake ----------------------------------------------------------

    def submit(self, request: NotificationRequest) -> None:
        now = self._now()
        self._tally = self._tally.roll_over(now.astimezone(self._zone).date())

        if request.late:
            request = _no_call(request)  # a call about something already past is no use

        if request.dedupe_key in self._delivered:
            self._tally.suppressed_duplicate += 1
            log.debug("suppressed duplicate %s", request.dedupe_key)
            return

        if self._switched_off is not None and self._switched_off(request):
            # Held, never dropped: it goes out through the normal policy when switched on.
            with self._lock:
                self._off_held.append(_no_call(request))  # a missed call is a voice note on ON
            self._tally.deferred += 1
            log.info("holding %s while switched off", request.dedupe_key)
            return

        blocked = self._mode_blocks(request)
        if blocked is not None and self._modes is not None:
            # Released at the next mode boundary, not at the end of a quiet
            # window - there may not be one today, and there was not.
            self._hold_until(request, self._modes.next_change(), blocked)
            return

        decision = self._policy.decide(
            request.notification_class, now, self._zone, self._tally.delivered
        )

        if decision.verdict is Verdict.DEFER:
            self._hold(request, now, decision.reason)
        elif decision.verdict is Verdict.BATCH:
            with self._lock:
                self._batched.append(request)
            self._tally.batched += 1
            log.info("batched %s: %s", request.dedupe_key, decision.reason)
        else:
            self._deliver(request)

    def _mode_blocks(self, request: NotificationRequest) -> str | None:
        """What the current situation will not accept right now (FR-61).

        Held rather than dropped. The point of a mode is to move something to
        a better moment, not to lose it - and a suppressed Naxova prompt is
        still a thing he needs to see this evening.
        """
        if self._modes is None:
            return None
        if request.notification_class is NotificationClass.CRITICAL:
            # Critical means it interrupts. If a mode could hold it back, the
            # word would mean nothing - and the one it holds will be the one
            # that mattered.
            return None
        context = self._modes.current()
        if request.project_key and request.project_key in suppressed_in(context.mode):
            return f"{request.project_key} is held back in {context.mode.value} mode"
        if not may_interrupt(context.mode, request.notification_class):
            return f"{request.notification_class.value} does not interrupt {context.mode.value}"
        return None

    def release_due(self) -> int:
        """Send anything whose window has opened. Called on each tick."""
        now = self._now()
        with self._lock:
            ready = [held for held in self._held if held.release_at <= now]
            self._held = [held for held in self._held if held.release_at > now]
        for held in ready:
            log.info("releasing %s held for %s", held.request.dedupe_key, held.reason)
            self._deliver(held.request)
        return len(ready)

    def release_switched_off(self, cap: int = SWITCHED_OFF_CAP) -> int:
        """Send what the switch held, oldest first: the newest `cap`, then one line for the rest.

        The older ones are not lost: the last message names each of them, and the log has them.
        """
        with self._lock:
            held, self._off_held = self._off_held, []
        if not held:
            return 0
        older, newest = held[:-cap] if len(held) > cap else [], held[-cap:]
        for request in newest:
            self.submit(request)
        if older:
            for request in older:
                log.info("held while off, summarised: %s", request.dedupe_key)
            names = [r.title or r.body.splitlines()[0][:80] for r in older]
            shown = names[:SUMMARY_NAMES]
            rest = len(names) - len(shown)
            body = "\n".join(f"- {name}" for name in shown) + (f"\n... {rest} more" if rest else "")
            now = self._now()
            self.submit(
                NotificationRequest(
                    dedupe_key=f"switched-off-more:{now.isoformat()}",
                    title=f"and {len(older)} more held while I was off",
                    body=body,
                    notification_class=NotificationClass.NORMAL,
                    due_at=now,
                )
            )
        return len(held)

    @property
    def held_while_off(self) -> int:
        return len(self._off_held)

    def drain_batched(self) -> list[NotificationRequest]:
        """Hand the folded-up ones to whoever is assembling a briefing."""
        with self._lock:
            pending, self._batched = self._batched, []
        return pending

    def accepts_normal_now(self) -> bool:
        """A normal message would go out now (not quiet hours, a blackout or a spent budget)."""
        now = self._now()
        delivered = self._tally.roll_over(now.astimezone(self._zone).date()).delivered
        decision = self._policy.decide(NotificationClass.NORMAL, now, self._zone, delivered)
        return decision.verdict is Verdict.DELIVER

    @property
    def tally(self) -> Tally:
        return self._tally

    @property
    def pending(self) -> int:
        return len(self._held) + len(self._batched) + len(self._off_held)

    # --- sent now, by a caller that already applied the rules -------------

    def send_now(self, request: NotificationRequest) -> None:
        """Out now, past the policy: for a caller (an escalation) that has checked the rules."""
        self._deliver(request)

    def call_now(self, request: NotificationRequest, words: str, on_result: Answer) -> bool:
        """One call, no retry, saying `words`; False when there is no call desk at all."""
        if self._calls is None:
            return False
        self._calls.ring_once(
            self._message(request),
            self._route(request),
            lambda: self._call_blocked(request),
            words,
            on_result,
        )
        return True

    def talk_now(
        self, request: NotificationRequest, words: str, start: StartTalk, on_result: Answer
    ) -> bool:
        """One live call, no retry (`words` as the voice note if it cannot ring); False when
        there is no call desk at all."""
        if self._calls is None:
            return False
        self._calls.talk_once(
            self._message(request),
            self._route(request),
            lambda: self._call_blocked(request),
            start,
            on_result,
        )
        return True

    def on_a_call(self) -> bool:
        return self._calls is not None and self._calls.on_a_call

    def blocked_now(self, request: NotificationRequest) -> str:
        """Why it may not interrupt him now (switched off, quiet hours, a mode); empty: it may."""
        return self._call_blocked(request)

    def call_refusal(self) -> str:
        """Why a call would not ring now (not set up, over the limits); empty when it would."""
        return "calls are not set up" if self._calls is None else self._calls.refusal()

    # --- delivery --------------------------------------------------------

    def _hold(self, request: NotificationRequest, now: datetime, reason: str) -> None:
        """Held because of the policy, so the policy says when it comes back."""
        release_at = self._policy.releases_at(now, self._zone)
        if release_at is None:  # pragma: no cover - a policy defer implies a window
            self._deliver(request)
            return
        self._hold_until(request, release_at, reason)

    def _hold_until(self, request: NotificationRequest, release_at: datetime, reason: str) -> None:
        with self._lock:
            # A call held until later is no longer on time: it goes as a voice note then.
            self._held.append(Held(request=_no_call(request), release_at=release_at, reason=reason))
        self._tally.deferred += 1
        log.info("holding %s until %s (%s)", request.dedupe_key, release_at.isoformat(), reason)

    def _workspace_of(self, request: NotificationRequest) -> str:
        """The one place a notification learns whose workspace it is about."""
        if not request.project_key or self._workspace_name is None:
            return ""
        return self._workspace_name(request.project_key)

    def _message(self, request: NotificationRequest) -> OutboundMessage:
        return OutboundMessage(
            dedupe_key=request.dedupe_key,
            title=request.title,
            body=request.body,
            notification_class=request.notification_class,
            late=request.late,
            workspace=self._workspace_of(request),
            voice=request.voice,
            speaker=request.speaker,
            approvals=request.approvals,
        )

    def _route(self, request: NotificationRequest) -> list[Channel]:
        """The channels to try, in order: the account first for what is important."""
        if request.approvals:  # the bot first: only it shows Approve / Decline buttons
            return [*self._channels, *([self._account] if self._account is not None else [])]
        if self._account is not None and request.notification_class in FROM_ACCOUNT:
            return [self._account, *self._channels]
        return self._channels

    def _deliver(self, request: NotificationRequest) -> None:
        message = self._message(request)
        if self._spoken(request, message):
            self._counted(request, "voice")
            return
        for channel in self._route(request):
            result = channel.send(message)
            if result.delivered:
                self._counted(request, result.channel)
                if result.detail:
                    log.warning("note on %s: %s", request.dedupe_key, result.detail)
                return
            # Recorded, not swallowed: a silent failure is indistinguishable
            # from nothing having been due.
            log.warning(
                "delivery failed on %s for %s: %s",
                result.channel,
                request.dedupe_key,
                result.detail,
            )
        self._tally.failed += 1
        log.error("every channel failed for %s", request.dedupe_key)

    def _counted(self, request: NotificationRequest, via: str) -> None:
        self._delivered.add(request.dedupe_key)
        self._tally.delivered += 1
        log.info("delivered %s via %s", request.dedupe_key, via)

    def _spoken(self, request: NotificationRequest, message: OutboundMessage) -> bool:
        """A call or voice note handed to its own path (which runs off this thread)."""
        channels = self._route(request)
        if request.deliver is Delivery.CALL and self._calls is not None:
            self._calls.place(message, channels, lambda: self._call_blocked(request))
            return True
        if request.deliver is not Delivery.TEXT and self._voice is not None:
            return self._voice.deliver(message, channels)
        return False

    def _call_blocked(self, request: NotificationRequest) -> str:
        """Why a call may not ring now: not the main computer, switched off, or quiet hours and
        modes unless critical."""
        if self._standby() is not None:
            return "this is not the main computer now"
        if self._switched_off is not None and self._switched_off(request):
            return "switched off"
        if request.notification_class is NotificationClass.CRITICAL:
            return ""
        decision = self._policy.decide(request.notification_class, self._now(), self._zone, 0)
        if decision.verdict is Verdict.DEFER:
            return decision.reason
        return self._mode_blocks(request) or ""


def _no_call(request: NotificationRequest) -> NotificationRequest:
    """The same request as a voice note, if it was a call."""
    if request.deliver is Delivery.CALL:
        return replace(request, deliver=Delivery.VOICE)
    return request

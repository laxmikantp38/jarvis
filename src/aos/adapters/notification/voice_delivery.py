"""Reminders that are heard: a voice note in the speaker's voice, or a real call to his phone.

The notifier decides whether something goes out now; this decides how it is said. Both paths
run off the caller's thread, because speaking takes seconds and a call takes most of a minute,
and the scheduler holds its lock while it hands things over.

- A voice note: the words in the speaker's voice (ElevenLabs, Magpie behind it) as OGG/Opus,
  with the text as its caption. If speaking or the upload fails, the text goes instead.
- A call: the assistant's own Telegram account rings the configured target only. Answered: the
  reminder plays twice and the call ends. Missed or declined: the voice note goes, and the call
  is tried once more after `retry_after_min`. Then it stops. A call that cannot be placed (not
  set up, switched off, quiet hours for anything not critical, or the hourly or daily limit)
  becomes the voice note.

A live call ("call me" with no fixed message) rings the same way, then bridges the call to a
voice conversation until it ends; it is logged as `notify.call` with mode live.

Every voice note and call is logged as `notify.voice` / `notify.call` with its outcome.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from aos.adapters.notification.rate_limited import Cancellable, run_later
from aos.common.logging_setup import redact
from aos.domain.notification.call_budget import CallBudget
from aos.domain.notification.spoken import spoken_words
from aos.ports.caller import Caller, CallOutcome, CallResult, LiveCaller, StartTalk
from aos.ports.channel import Channel, DeliveryResult, OutboundMessage

log = logging.getLogger(__name__)

CAPTION_LIMIT = 1000
NOT_SET_UP = "caller not set up"

Speak = Callable[[str, str], Path]
"""(words, speaker member key) -> an OGG/Opus voice note; raises when it cannot speak."""
Announce = Callable[[str, dict[str, Any]], None]
Run = Callable[[Callable[[], object]], None]
Later = Callable[[float, Callable[[], None]], Cancellable | None]
Blocked = Callable[[], str]
"""Why a call may not ring right now (switched off, quiet hours); empty when it may."""
Answer = Callable[[CallResult | None], None]
"""Told how one call went; None when it was not placed (and the voice note went instead)."""


class VoiceWire(Protocol):
    def send_voice_note(self, note: Path, caption: str) -> DeliveryResult: ...


def in_background(work: Callable[[], object]) -> None:
    threading.Thread(target=work, name="spoken-delivery", daemon=True).start()


def _voice_wire(channels: list[Channel]) -> VoiceWire | None:
    for channel in channels:
        if callable(getattr(channel, "send_voice_note", None)):
            return channel  # type: ignore[return-value]
    return None


def _send_text(message: OutboundMessage, channels: list[Channel]) -> bool:
    return any(channel.send(message).delivered for channel in channels)


class VoiceCourier:
    def __init__(
        self,
        speak: Speak,
        announce: Announce | None = None,
        run: Run = in_background,
        *,
        enabled: bool = True,
    ) -> None:
        self._speak = speak
        self._announce = announce
        self._run = run
        self._enabled = enabled
        """`[telegram] voice_messages`: off, everything it is handed goes as text."""

    def words(self, message: OutboundMessage) -> str:
        return spoken_words(message.title, message.body, message.speaker, late=message.late)

    def note(self, message: OutboundMessage, words: str = "") -> Path:
        """The message spoken (or `words` instead, as given), as a file; raises when it cannot."""
        return self._speak(words or self.words(message), message.speaker)

    def deliver(self, message: OutboundMessage, channels: list[Channel], why: str = "") -> bool:
        """Send it as a voice note off this thread; False when no channel can carry one."""
        if not self._enabled or _voice_wire(channels) is None:
            return False
        self._run(lambda: self.send_now(message, channels, why))
        return True

    def send_now(self, message: OutboundMessage, channels: list[Channel], why: str = "") -> str:
        """The voice note now, or the text when it cannot be spoken. Returns the outcome."""
        reason = self._try_voice(message, channels)
        if not reason:
            self._log(message, "sent", why)
            return "sent"
        log.warning("voice note %s not sent (%s); sending the text", message.dedupe_key, reason)
        outcome = "text instead" if _send_text(message, channels) else "failed"
        self._log(message, outcome, "; ".join(r for r in (why, reason) if r))
        return outcome

    def _try_voice(self, message: OutboundMessage, channels: list[Channel]) -> str:
        """Empty when the voice note went; otherwise why it did not."""
        if not self._enabled:
            return "voice messages are off"
        wire = _voice_wire(channels)
        if wire is None:
            return "no channel takes voice notes"
        try:
            result = wire.send_voice_note(self.note(message), message.rendered()[:CAPTION_LIMIT])
        except Exception as failure:  # a voice failure must never lose the reminder
            return f"could not speak it: {failure}"
        return "" if result.delivered else f"voice note not delivered: {result.detail}"

    def _log(self, message: OutboundMessage, outcome: str, reason: str) -> None:
        _announce(
            self._announce,
            "notify.voice",
            {
                "title": f"Voice note {outcome}: {message.title or message.body[:60]}",
                "outcome": outcome,
                "reason": reason,
                "key": message.dedupe_key,
                "speaker": message.speaker,
            },
        )


@dataclass(frozen=True)
class CallRules:
    ring_seconds: int = 30
    retry_after_min: int = 5
    max_per_hour: int = 6
    max_per_day: int = 30


class CallDesk:
    def __init__(  # noqa: PLR0913 - the collaborators a call needs, the last ones optional
        self,
        caller: Callable[[], Caller | None],
        courier: VoiceCourier,
        now: Callable[[], datetime],
        rules: CallRules | None = None,
        *,
        announce: Announce | None = None,
        later: Later = run_later,
        run: Run = in_background,
    ) -> None:
        self._caller = caller
        self._courier = courier
        self._now = now
        self._rules = rules or CallRules()
        self._budget = CallBudget(self._rules.max_per_hour, self._rules.max_per_day)
        self._announce = announce
        self._later = later
        self._run = run
        self._line = threading.Lock()
        """One call at a time: a second reminder waits for the first call to end."""
        self._told_not_set_up = False

    def place(self, message: OutboundMessage, channels: list[Channel], blocked: Blocked) -> None:
        """Ring him about this, off the caller's thread; see the module notes for what follows."""
        self._run(lambda: self.attempt(message, channels, blocked, 1))

    def attempt(
        self, message: OutboundMessage, channels: list[Channel], blocked: Blocked, attempt: int
    ) -> CallResult | None:
        """One try. None when it was not placed; the first try then sends the voice note."""
        with self._line:
            caller, refusal = self._ready(blocked)
            result = None if caller is None else self._ring(caller, message)
        if result is None:
            self._not_placed(message, channels, refusal, attempt)
            return None
        self._log(message, result.outcome.value, result.reason, attempt)
        if result.outcome is CallOutcome.ANSWERED or attempt > 1:
            return result
        self._courier.send_now(message, channels, f"call {result.outcome.value}")
        if result.outcome in {CallOutcome.MISSED, CallOutcome.DECLINED}:
            self._later(
                self._rules.retry_after_min * 60.0,
                lambda: self._retry(message, channels, blocked),
            )
        return result

    def ring_once(
        self,
        message: OutboundMessage,
        channels: list[Channel],
        blocked: Blocked,
        words: str = "",
        on_result: Answer | None = None,
    ) -> None:
        """One call off the caller's thread, no retry: an escalation decides what comes next.

        Not placed (not set up, blocked, over the limits) or failed: the voice note goes
        instead. Missed or declined: nothing more here. `words` replace the spoken message.
        """

        def work() -> None:
            with self._line:
                caller, refusal = self._ready(blocked)
                result = None if caller is None else self._ring(caller, message, words)
            if result is None:
                self._not_placed(message, channels, refusal, 1)
            else:
                self._log(message, result.outcome.value, result.reason, 1)
                if result.outcome is CallOutcome.FAILED:
                    self._courier.send_now(message, channels, "call failed")
            if on_result is not None:
                on_result(result)

        self._run(work)

    def talk_once(
        self,
        message: OutboundMessage,
        channels: list[Channel],
        blocked: Blocked,
        start: StartTalk,
        on_result: Answer | None = None,
    ) -> None:
        """A live call off the caller's thread: he talks, the voice answers and acts. No retry.

        One call at a time: asked while a call is on, nothing rings (logged). Not placed or
        failed: the voice note of the message goes instead, as for `ring_once`.
        """

        def work() -> None:
            if not self._line.acquire(blocking=False):
                self._log(message, "not placed", "a call is already on", 1, mode="live")
                return
            try:
                caller, refusal = self._ready(blocked)
                result = None if caller is None else self._talk(caller, start)
            finally:
                self._line.release()
            if result is None:
                self._not_placed(message, channels, refusal, 1)
            else:
                self._log(message, result.outcome.value, result.reason, 1, mode="live")
                if result.outcome is CallOutcome.FAILED:
                    self._courier.send_now(message, channels, "live call failed")
            if on_result is not None:
                on_result(result)

        self._run(work)

    @property
    def on_a_call(self) -> bool:
        return self._line.locked()

    def refusal(self) -> str:
        """Why a call would not ring now (not set up, over the limits); empty when it would.

        A look only: nothing is spent, and the switch and quiet hours are the notifier's say.
        """
        if self._caller() is None:
            return NOT_SET_UP
        return self._budget.refusal(self._now())

    def _ring(self, caller: Caller, message: OutboundMessage, words: str = "") -> CallResult:
        try:
            audio = self._courier.note(message, words)
        except Exception as failure:  # nothing to play: the voice path says it as text
            return CallResult(CallOutcome.FAILED, f"could not speak it: {failure}")
        self._budget.spend(self._now())
        try:
            return caller.call(audio, ring_seconds=self._rules.ring_seconds)
        except Exception as failure:  # the caller promises not to raise; a slip is a failure
            return CallResult(CallOutcome.FAILED, str(failure) or type(failure).__name__)

    def _talk(self, caller: Caller, start: StartTalk) -> CallResult:
        if not isinstance(caller, LiveCaller):
            return CallResult(CallOutcome.FAILED, "this caller cannot hold a live call")
        self._budget.spend(self._now())
        try:
            return caller.talk(start, ring_seconds=self._rules.ring_seconds)
        except Exception as failure:  # the caller promises not to raise; a slip is a failure
            return CallResult(CallOutcome.FAILED, str(failure) or type(failure).__name__)

    def _retry(self, message: OutboundMessage, channels: list[Channel], blocked: Blocked) -> None:
        self.attempt(message, channels, blocked, 2)

    def _ready(self, blocked: Blocked) -> tuple[Caller | None, str]:
        """The caller when a call may ring now; otherwise None and the reason."""
        caller = self._caller()
        if caller is None:
            return None, NOT_SET_UP
        refusal = blocked() or self._budget.refusal(self._now())
        return (None, refusal) if refusal else (caller, "")

    def _not_placed(
        self, message: OutboundMessage, channels: list[Channel], reason: str, attempt: int
    ) -> None:
        quiet = reason == NOT_SET_UP and self._told_not_set_up
        if reason == NOT_SET_UP and not quiet:
            self._told_not_set_up = True
            log.warning("a reminder asked for a call, but the %s; sending voice notes", reason)
        if not quiet:
            self._log(message, "not placed", reason, attempt)
        if attempt == 1:
            self._courier.send_now(message, channels, f"call not placed: {reason}")

    def _log(
        self, message: OutboundMessage, outcome: str, reason: str, attempt: int, mode: str = ""
    ) -> None:
        what = "Call" if attempt == 1 else "Second call"
        if mode:
            what = f"{mode.capitalize()} call"
        data = {
            "title": f"{what} {outcome}: {message.title or message.body[:60]}",
            "outcome": outcome,
            "reason": reason,
            "attempt": str(attempt),
            "key": message.dedupe_key,
        }
        if mode:
            data["mode"] = mode
        _announce(self._announce, "notify.call", data)


def _announce(announce: Announce | None, kind: str, data: dict[str, str]) -> None:
    if announce is None:
        return
    try:
        announce(kind, {key: redact(value) for key, value in data.items()})
    except Exception:  # the log is a courtesy; the reminder itself already went
        log.warning("could not log %s", kind, exc_info=True)

"""`telegram.call_owner`: any member rings his Telegram, as themselves.

"Call me" rings now; "call me in 10 minutes" or "call me at 6 pm" adds a one-off routine item
marked deliver=call, which the scheduler rings at that time. Rung now without a fixed message,
the call is live: when he answers, a voice conversation takes his instructions on the call and
acts through the same tools. With a message (or live=false), the call says it and hangs up.
A later call keeps its message (without one, a short status line), like any reminder.

A member may also call without being asked, when something urgent cannot wait for a message: they
say why, the talk opens with it, quiet hours and modes hold it back, and each member has
`OWN_CALLS_A_DAY` of those.

When he asked, quiet hours do not hold it back. The global switch and the call desk's limits
(6 an hour, 30 a day) still apply. A call that cannot ring (the account not set up, or a limit
reached) becomes a voice note, and the result says so.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from typing import Protocol

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.ports.execution import ToolResult

CALL_OWNER = "telegram.call_owner"
TITLE = "You asked for a call"
OWN_CALLS_A_DAY = 2
"""Calls one member may make in a day without being asked."""
ASKED_OF = frozenset({"chief", "assistant", ""})
"""They run his day: a call of theirs is one he asked for, unless they say otherwise."""
FALSE = frozenset({"false", "no", "0", "off"})
LONGEST_WAIT = 24 * 60
"""in_minutes beyond a day is a date and a time, not a number of minutes."""

SPECS = (
    ToolSpec(
        CALL_OWNER,
        "ring the owner's Telegram from the assistant's own account: now for a live talk "
        "(or a message), or at a time he names",
        "his phone rings now, or a one-off call is added to his routine",
        Level.OBSERVE,
        optional=("message", "at", "date", "in_minutes", "live", "he_asked"),
        reads_untrusted_content=False,
        guidance=(
            "You ring him as yourself. When he asks to be called: he_asked=yes; with no other "
            "input it is a live call now, where he talks and gives instructions. "
            "On your own (he_asked=no) only when something urgent needs him now and a message "
            "would be too late, like a broken checkout or a live post that is wrong: message "
            "says in one or two spoken sentences what happened and what you need, and he can "
            "answer you on the call; at most two a day, never for a report, good news or an "
            "approval (those remind and ring by themselves). "
            "When he asked, message is a fixed thing to say when he answers, short and spoken, "
            "then it hangs up (live=false does the same with a status line). "
            "Later: in_minutes (like 10), or at as HH:MM or like 6 pm (today, or on date "
            "YYYY-MM-DD); a later call says its message. A time already passed today fails: ask "
            "him whether he means tomorrow."
        ),
    ),
)


class Ring(Protocol):
    def __call__(
        self, words: str, speaker: str, live: bool = False, *, own_idea: bool = False
    ) -> tuple[bool, str]:
        """Ring him now; live talks with him instead of saying `words` (which are still the
        voice note if it cannot ring). `own_idea`: he did not ask for it.
        Returns whether anything went, and what in a sentence."""
        ...


Schedule = Callable[[dict[str, str]], ToolResult]
"""routine.add's own invoke: the one-off item for a later call."""


def status_line(speaker: str, waiting: int | None) -> str:
    """What the call says when he gave no message."""
    opening = "Sir, you asked me to call." if speaker == "assistant" else "You asked me to call."
    if not waiting:
        return f"{opening} All is in hand; nothing is waiting on you right now."
    things = "approval is" if waiting == 1 else "approvals are"
    return f"{opening} {waiting} {things} waiting on you; the details are in chat."


@dataclass(frozen=True)
class CallOwner:
    ring: Ring
    schedule: Schedule
    status: Callable[[], str]
    speaker: Callable[[], str]
    """The member whose voice says it: the one running the job."""
    now: Callable[[], datetime]
    zone: tzinfo
    name_of: Callable[[str], str] = lambda key: key
    own_calls: dict[tuple[str, date], int] = field(default_factory=dict)
    """How many unasked calls each member has made, by day."""

    @property
    def name(self) -> str:
        return CALL_OWNER

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        message = inputs.get("message", "").strip()
        words = message or self.status()
        at = inputs.get("at", "").strip()
        minutes = inputs.get("in_minutes", "").strip()
        speaker = self.speaker()
        asked = inputs.get("he_asked", "").strip().lower()
        if asked in FALSE if asked else speaker not in ASKED_OF:
            return self._own_idea(message, speaker, later=bool(at or minutes))
        if at or minutes:
            if speaker not in ASKED_OF:  # it rings as a reminder, in the assistant's voice
                words = f"{self.name_of(speaker)} asked me to call you. {words}"
            return self._later(words, at, minutes, inputs.get("date", "").strip())
        flag = inputs.get("live", "").strip().lower()
        live = flag not in FALSE if flag else not message
        went, said = self.ring(words, speaker, live)
        return self._told(went, said, words, live=live)

    def _own_idea(self, message: str, speaker: str, *, later: bool) -> ToolResult:
        """He did not ask: only now, with a reason, and not more than a few times a day."""
        spent = (speaker, self.now().astimezone(self.zone).date())
        used = self.own_calls.get(spent, 0)
        refusal = ""
        if later:
            refusal = "A call for later is only for when he asked for one (he_asked=yes)."
        elif not message:
            refusal = "Say in message what is urgent and what you need from him."
        elif used >= OWN_CALLS_A_DAY:
            refusal = f"You already called him {used} times today; put it in your reply instead."
        if refusal:
            return self._told(False, refusal, message, live=True)
        went, said = self.ring(message, speaker, True, own_idea=True)
        if went:
            self.own_calls[spent] = used + 1
        return self._told(went, said, message, live=True)

    @staticmethod
    def _told(went: bool, said: str, words: str, *, live: bool) -> ToolResult:
        if not went:
            return ToolResult(
                ok=False, error=said, stage="call", outputs={"status": "failed", "reason": said}
            )
        return ToolResult(
            ok=True,
            outputs={
                "status": "done",
                "said": said,
                "mode": "live" if live else "message",
                "words": words,
            },
            landed=("a call to his Telegram",),
        )

    def _later(self, words: str, at: str, minutes: str, on: str) -> ToolResult:
        if minutes:
            if not minutes.isdigit() or not 1 <= int(minutes) <= LONGEST_WAIT:
                reason = "in_minutes is a whole number from 1 to 1440."
                return ToolResult(
                    ok=False, error=reason, stage="inputs", outputs={"status": "failed"}
                )
            when = (self.now() + timedelta(minutes=int(minutes))).astimezone(self.zone)
            at, on = f"{when:%H:%M}", when.date().isoformat()
        item = {"title": TITLE, "time": at, "note": words, "deliver": "call"}
        if on:
            item["date"] = on
        return self.schedule(item)

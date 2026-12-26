"""`telegram.call_owner`: he asked to be called, so his Telegram rings from the assistant's account.

"Call me" rings now; "call me in 10 minutes" or "call me at 6 pm" adds a one-off routine item
marked deliver=call, which the scheduler rings at that time. Rung now without a fixed message,
the call is live: when he answers, a voice conversation takes his instructions on the call and
acts through the same tools. With a message (or live=false), the call says it and hangs up.
A later call keeps its message (without one, a short status line), like any reminder.

Because he asked, quiet hours do not hold it back. The global switch and the call desk's limits
(6 an hour, 30 a day) still apply. A call that cannot ring (the account not set up, or a limit
reached) becomes a voice note, and the result says so.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Protocol

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.ports.execution import ToolResult

CALL_OWNER = "telegram.call_owner"
TITLE = "You asked for a call"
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
        optional=("message", "at", "date", "in_minutes", "live"),
        reads_untrusted_content=False,
        guidance=(
            "Only when he asks to be called. Now, with no other input: a live call where he "
            "talks and gives instructions. message: a fixed thing to say when he answers, short "
            "and spoken, then it hangs up (live=false does the same with a status line). "
            "Later: in_minutes (like 10), or at as HH:MM or like 6 pm (today, or on date "
            "YYYY-MM-DD); a later call says its message. A time already passed today fails: ask "
            "him whether he means tomorrow."
        ),
    ),
)


class Ring(Protocol):
    def __call__(self, words: str, speaker: str, live: bool = False) -> tuple[bool, str]:
        """Ring him now; live talks with him instead of saying `words` (which are still the
        voice note if it cannot ring). Returns whether anything went, and what in a sentence."""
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

    @property
    def name(self) -> str:
        return CALL_OWNER

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        message = inputs.get("message", "").strip()
        words = message or self.status()
        at = inputs.get("at", "").strip()
        minutes = inputs.get("in_minutes", "").strip()
        if at or minutes:
            return self._later(words, at, minutes, inputs.get("date", "").strip())
        flag = inputs.get("live", "").strip().lower()
        live = flag not in FALSE if flag else not message
        went, said = self.ring(words, self.speaker(), live)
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

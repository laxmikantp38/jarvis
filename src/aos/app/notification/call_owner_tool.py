"""`telegram.call_owner`: he asked to be called, so his Telegram rings from the assistant's account.

"Call me" rings now; "call me in 10 minutes" or "call me at 6 pm" adds a one-off routine item
marked deliver=call, which the scheduler rings at that time. When he answers, the call says the
message (or, without one, a short status line).

Because he asked, quiet hours do not hold it back. The global switch and the call desk's limits
(6 an hour, 30 a day) still apply. A call that cannot ring (the account not set up, or a limit
reached) becomes a voice note, and the result says so.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.ports.execution import ToolResult

CALL_OWNER = "telegram.call_owner"
TITLE = "You asked for a call"
LONGEST_WAIT = 24 * 60
"""in_minutes beyond a day is a date and a time, not a number of minutes."""

SPECS = (
    ToolSpec(
        CALL_OWNER,
        "ring the owner's Telegram from the assistant's own account and say a message when he "
        "answers, now or at a time he names",
        "his phone rings now, or a one-off call is added to his routine",
        Level.OBSERVE,
        optional=("message", "at", "date", "in_minutes"),
        reads_untrusted_content=False,
        guidance=(
            "Only when he asks to be called. message: what to say when he answers, short and "
            "spoken (without it, a status line). Now: no other input. Later: in_minutes (like "
            "10), or at as HH:MM or like 6 pm (today, or on date YYYY-MM-DD). A time already "
            "passed today fails: ask him whether he means tomorrow."
        ),
    ),
)

Ring = Callable[[str, str], tuple[bool, str]]
"""(words, speaker member key) -> (whether anything went, what happened in one sentence)."""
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
        words = inputs.get("message", "").strip() or self.status()
        at = inputs.get("at", "").strip()
        minutes = inputs.get("in_minutes", "").strip()
        if at or minutes:
            return self._later(words, at, minutes, inputs.get("date", "").strip())
        went, said = self.ring(words, self.speaker())
        if not went:
            return ToolResult(
                ok=False, error=said, stage="call", outputs={"status": "failed", "reason": said}
            )
        return ToolResult(
            ok=True,
            outputs={"status": "done", "said": said, "words": words},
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

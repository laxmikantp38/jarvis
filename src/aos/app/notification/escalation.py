"""Important things that wait on the owner: reminders first, then calls, then it stops.

Pure step logic, no clock and no I/O: given where each item stands and the time, it says what
happens next. The service in `escalator.py` reads the state, asks this, sends, and saves.

The timeline of one item, with the default settings:
- reminder 1 is the item itself (the approval card, or the finished job's report), at 0;
- reminder 2 is a short message at +5 min, reminder 3 a voice note at +10;
- call 1 at +15 (one reminder gap after reminder 3), call 2 at +20 and call 3 at +25;
- then it stops, "escalation exhausted". Never more than `calls` calls for one item.

Several items waiting at once share: one reminder lists every item due, and one call reads up
to three of them, so he is never called once per item.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

APPROVAL = "approval"
JOB = "job"
KINDS = (APPROVAL, JOB)
EXHAUSTED = "exhausted"
READ_ON_A_CALL = 3
"""Items a single call names; the rest are counted."""
_NUMBERS = {2: "two", 3: "three", 4: "four", 5: "five"}


@dataclass(frozen=True, slots=True)
class Rules:
    """`[escalation]` in the settings."""

    enabled: bool = True
    reminders: int = 3
    """Including the first, which is the item itself (the card or the report)."""
    calls: int = 3
    reminder_gap: timedelta = timedelta(minutes=5)
    call_gap: timedelta = timedelta(minutes=5)

    @property
    def last(self) -> int:
        """The step after which nothing more is sent."""
        return self.reminders + self.calls


class Next(StrEnum):
    REMIND = "reminder"
    VOICE = "voice reminder"
    CALL = "call"
    NOTHING = "nothing"


@dataclass(frozen=True, slots=True)
class Item:
    """What the escalation is about, as it stands now."""

    title: str = ""
    """One line that names it, e.g. "Kiara needs your approval: Push your code in bazaar?"."""
    closed: str = ""
    """Why it no longer waits on him (approved, declined, expired, cancelled); empty if it does."""
    ready_at: datetime | None = None
    """Since when it waits on him; None while the work behind it is still running."""
    member: str = ""
    """The team member whose item it is and who may talk about it on a call (a discussion of
    their plan); empty means the assistant reads it out as before."""


@dataclass(frozen=True, slots=True)
class Escalation:
    """One item's place in its timeline. Persisted, so a restart carries on from here."""

    item_kind: str
    item_id: str
    started_at: datetime
    step: int = 0
    """Steps done: 0 while it is only flagged, 1 once it waits on him (reminder 1 is the item)."""
    next_at: datetime | None = None
    stopped_reason: str = ""
    critical: bool = False
    """Critical items may remind and ring in quiet hours; nothing else does."""

    @property
    def key(self) -> str:
        return f"{self.item_kind}:{self.item_id}"

    @property
    def active(self) -> bool:
        return not self.stopped_reason

    @property
    def armed(self) -> bool:
        """Flagged, but the item does not wait on him yet (a job still running)."""
        return self.active and self.step == 0

    def due(self, now: datetime) -> bool:
        return self.active and self.step > 0 and self.next_at is not None and self.next_at <= now

    def begun(self, ready_at: datetime, rules: Rules) -> Escalation:
        """It waits on him now; the item itself was reminder 1."""
        at = max(ready_at, self.started_at)
        if rules.last <= 1:
            return replace(self, step=1, next_at=None, stopped_reason=EXHAUSTED)
        return replace(self, step=1, next_at=at + rules.reminder_gap)

    def advanced(self, now: datetime, rules: Rules) -> Escalation:
        """One step done at `now`; past the last one it is exhausted."""
        done = next_step(self, rules)
        step = self.step + 1
        if step >= rules.last:
            return replace(self, step=step, next_at=None, stopped_reason=EXHAUSTED)
        gap = rules.call_gap if done is Next.CALL else rules.reminder_gap
        return replace(self, step=step, next_at=now + gap)

    def stopped(self, reason: str) -> Escalation:
        return replace(self, next_at=None, stopped_reason=reason)


def next_step(escalation: Escalation, rules: Rules) -> Next:
    """What its next step is, whenever it falls due."""
    step = escalation.step
    if not escalation.active or step == 0 or step >= rules.last:
        return Next.NOTHING
    if step < rules.reminders:
        return Next.VOICE if step + 1 == rules.reminders else Next.REMIND
    return Next.CALL


@dataclass(frozen=True, slots=True)
class Plan:
    remind: tuple[Escalation, ...] = ()
    voice: bool = False
    """The shared reminder goes as a voice note: one of its items is at its last reminder."""
    call: tuple[Escalation, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.remind and not self.call


def plan(
    escalations: Sequence[Escalation],
    now: datetime,
    rules: Rules,
    *,
    quiet: bool = False,
    last_call_at: datetime | None = None,
) -> Plan:
    """What goes out now.

    `quiet`: quiet hours (or a mode that holds important things back), so only critical items
    move; the rest wait and carry on from the same step when it ends. A call is never placed
    within `call_gap` of the last one, and when one is placed, every item in its call phase is
    on it, so the items share their calls.
    """
    allowed = [e for e in escalations if e.active and e.step > 0 and (e.critical or not quiet)]
    due = [e for e in allowed if e.due(now)]
    remind = [e for e in due if next_step(e, rules) in {Next.REMIND, Next.VOICE}]
    calling = any(next_step(e, rules) is Next.CALL for e in due)
    if calling and last_call_at is not None and now - last_call_at < rules.call_gap:
        calling = False
    call = [e for e in allowed if next_step(e, rules) is Next.CALL] if calling else []
    return Plan(
        remind=tuple(remind),
        voice=any(next_step(e, rules) is Next.VOICE for e in remind),
        call=tuple(call),
    )


# --- the words ----------------------------------------------------------------------------


def _count(n: int) -> str:
    return _NUMBERS.get(n, str(n))


def reminder_text(lines: Sequence[str]) -> tuple[str, str]:
    """(title, body) of a shared reminder; each line names one item, with its id."""
    if len(lines) == 1:
        return "Still waiting on you", lines[0]
    return f"{_count(len(lines))} things are waiting on you", "\n".join(f"- {x}" for x in lines)


def call_words(titles: Sequence[str]) -> str:
    """What a call says, in her words: up to three items, the rest counted."""
    said = [t.strip().rstrip(".") for t in titles if t.strip()]
    if not said:
        return "Sir, something is waiting on you."
    if len(said) == 1:
        return f"Sir, {said[0]}."
    named = said[:READ_ON_A_CALL]
    rest = len(said) - len(named)
    tail = f" And {rest} more." if rest else ""
    return f"Sir, {_count(len(said))} things need you: " + ". ".join(named) + "." + tail


def still_waiting_text(lines: Sequence[str]) -> tuple[str, str]:
    """The one text after he answers a call: what is still waiting, so nothing is lost."""
    if not lines:
        return "Thanks for picking up", "Nothing is waiting on you now."
    return "Still waiting on you (no more calls about these)", "\n".join(f"- {x}" for x in lines)

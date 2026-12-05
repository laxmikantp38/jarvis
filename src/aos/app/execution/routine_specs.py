"""The routine family of the catalogue: his alarms and reminders, over the alarm service.

Kept apart from `catalogue.py` only for its length. Removing an item cannot be undone (a
seeded one would also come back on restart), so it waits for his tap; switching one off is
the safe way and needs none.
"""

from __future__ import annotations

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec

_ITEM = (
    "item is the item's title or key, as routine.list shows it (a unique part of the title "
    "is enough). An unknown item fails with the list of items."
)

_DELIVER = (
    "deliver: text (default), voice (a voice note in your voice on Telegram) or call (a real "
    "Telegram call to his phone; a voice note when a call cannot be made)."
)


def _spec(
    name: str, capability: str, effects: str, level: Level, *inputs: str, **extra: object
) -> ToolSpec:
    mine = {"reads_untrusted_content": False, **extra}
    return ToolSpec(name, capability, effects, level, inputs=inputs, **mine)  # type: ignore[arg-type]


ROUTINE = (
    _spec(
        "routine.list",
        "list his routine: every alarm and reminder with when it next goes off",
        "none",
        Level.OBSERVE,
        idempotent=True,
        guidance=(
            "Times are in his own zone. Also returns approvals_waiting: how many approvals "
            "are waiting on him from the team."
        ),
    ),
    _spec(
        "routine.next",
        "the next alarm or reminder that will go off, and the two after it",
        "none",
        Level.OBSERVE,
        idempotent=True,
    ),
    _spec(
        "routine.add",
        "add a reminder or a routine item to his alarms",
        "adds an alarm; it can be switched off or removed later",
        Level.SAFE,
        "title",
        "time",
        optional=("days", "date", "note", "channel", "deliver"),
        guidance=(
            "time as HH:MM (24-hour) or like 5 pm. Without days or date it is a one-off for "
            "today; date (YYYY-MM-DD) makes a one-off that day; days repeats it: daily, "
            "weekdays, weekends, or names like mon,wed or tue-sat. A time already passed today "
            "fails and gives tomorrow's date: ask him first. channel: telegram (default), "
            "telegram-voice, in-app or beep. "
            f"{_DELIVER}"
        ),
    ),
    _spec(
        "routine.change",
        "change a routine item's time, days, how it is said, or switch it on or off",
        "edits an alarm; the old values are in the result",
        Level.SAFE,
        "item",
        optional=("time", "days", "enabled", "deliver"),
        guidance=(f"{_ITEM} time and days as in routine.add; enabled is true or false. {_DELIVER}"),
    ),
    _spec(
        "routine.snooze",
        "snooze an alarm that is ringing now",
        "it rings again after the snooze",
        Level.OBSERVE,
        "item",
        optional=("minutes",),
        guidance=f"{_ITEM} minutes is 10 (default) or 30. Only a ringing alarm can be snoozed.",
    ),
    _spec(
        "routine.remove",
        "delete a routine item for good",
        "the alarm is gone and cannot be brought back",
        Level.APPROVAL,
        "item",
        guidance=(
            f"{_ITEM} Prefer routine.change with enabled=false; the starting routine "
            "(wake, gym, standup) can only be switched off."
        ),
    ),
)

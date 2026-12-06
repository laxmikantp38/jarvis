"""The default routine, seeded once on first run.

These are starting values, not a fixed schedule. Each is editable and
disableable, and seeding never overwrites one the user has already changed.
"""

from __future__ import annotations

from datetime import time

from aos.domain.scheduling.automation import Automation
from aos.domain.scheduling.recurrence import EVERY_DAY, SUNDAY, WEEKDAYS, Recurrence
from aos.domain.scheduling.trigger import NotificationClass, Trigger
from aos.domain.team.members import CHIEF

DAILY_SUMMARY = "daily-summary"
WEEKLY_REPORT = "weekly-report"


def default_routine() -> list[Trigger]:
    return [
        Trigger(
            key="wake",
            title="Morning",
            body="Time to get up.",
            recurrence=Recurrence(at=time(6, 0), days=EVERY_DAY),
            # Critical: this one is allowed to interrupt, and is re-raised if
            # the machine was off when it came due.
            notification_class=NotificationClass.CRITICAL,
        ),
        Trigger(
            key="gym-leave",
            title="Gym",
            body="Head out now to stay on schedule.",
            recurrence=Recurrence(at=time(7, 30), days=EVERY_DAY),
            notification_class=NotificationClass.IMPORTANT,
        ),
        Trigger(
            key="gym-return",
            title="Wrap up at the gym",
            body="Leave now to be ready for the day.",
            recurrence=Recurrence(at=time(9, 10), days=EVERY_DAY),
            notification_class=NotificationClass.NORMAL,
        ),
        Trigger(
            key="client-standup",
            title="Client standup",
            body="Standup call in a few minutes.",
            recurrence=Recurrence(at=time(19, 50), days=WEEKDAYS),
            notification_class=NotificationClass.IMPORTANT,
        ),
    ]


DAILY_SUMMARY_BRIEF = (
    "Daily summary for the owner. Summarise today in a few short lines: jobs done and failed, "
    "approvals waiting on him, today's spend, notable events, and tomorrow's routine. Use the "
    "facts below and team.status; say plainly when something is unknown."
)
WEEKLY_REPORT_BRIEF = (
    "Weekly report for the owner. Run the weekly review: money, the goal, the work done and "
    "dropped, the patterns, and the focus for next week, from the review below. Keep it short "
    "and plain; he reads it on his phone."
)


def default_automations() -> list[Automation]:
    """The built-in reports: seeded once, switched off, so the owner turns them on himself."""
    return [
        Automation(
            id=DAILY_SUMMARY,
            name="Daily summary",
            member=CHIEF,
            instructions=DAILY_SUMMARY_BRIEF,
            recurrence=Recurrence(at=time(21, 0), days=EVERY_DAY),
            enabled=False,
        ),
        Automation(
            id=WEEKLY_REPORT,
            name="Weekly report",
            member=CHIEF,
            instructions=WEEKLY_REPORT_BRIEF,
            recurrence=Recurrence(at=time(19, 0), days=frozenset({SUNDAY})),
            enabled=False,
        ),
    ]

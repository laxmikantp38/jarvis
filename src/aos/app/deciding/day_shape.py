"""The parts of the day that are already spoken for.

These are defaults, not facts. A calendar will replace them; until then the
planner needs something truthful about the shape of a week, because planning
against an imaginary empty day is worse than not planning at all.

The office week runs Tuesday to Saturday. Sunday and Monday are the only days
with a real stretch of discretionary time, which is why they are worth
protecting.
"""

from __future__ import annotations

from datetime import date, time

from aos.domain.planning.plan import Attention, Commitment

DAY_START = time(6, 0)
DAY_END = time(23, 30)

TUESDAY, SATURDAY, SUNDAY = 1, 5, 6

# Named so the planner can say "the commute", not "the 19:00 block".
_GYM = Commitment("gym", time(7, 30), time(9, 15), Attention.AUDIO)
_COMMUTE_OUT = Commitment("commute out", time(10, 0), time(10, 30), Attention.AUDIO)
_OFFICE = Commitment("office", time(10, 30), time(19, 0))
_COMMUTE_HOME = Commitment("commute home", time(19, 0), time(19, 30), Attention.AUDIO)
_DINNER = Commitment("dinner", time(20, 30), time(21, 15))


def for_day(on: date) -> list[Commitment]:
    weekday = on.weekday()
    if TUESDAY <= weekday <= SATURDAY:
        return [_GYM, _COMMUTE_OUT, _OFFICE, _COMMUTE_HOME, _DINNER]
    return [_GYM, _DINNER]


def is_an_office_day(on: date) -> bool:
    return TUESDAY <= on.weekday() <= SATURDAY

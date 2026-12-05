"""When a trigger is next due. Pure arithmetic, no I/O, no model (AD-1).

Wall-clock times are what a person means: "wake me at 06:00" is 06:00 where the
person is, whatever the offset happens to be that day. So occurrences are
computed in the local zone and converted to UTC for storage (AD-16).
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY = range(7)
WEEKDAYS = frozenset({MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY})
EVERY_DAY = frozenset(range(7))

_SEARCH_HORIZON_DAYS = 8  # a week plus one, enough for any weekday set
_MONTHS_AHEAD = 3  # a day-of-month always turns up within this many months
MAX_MONTH_DAY = 31


@dataclass(frozen=True, slots=True)
class Recurrence:
    """A wall-clock time: on chosen weekdays, once on a date, or on a day of the month."""

    at: time
    days: frozenset[int] = EVERY_DAY
    on: date | None = None
    """Set for a one-time schedule: it fires on this local date and never again."""
    month_day: int | None = None
    """Set for a monthly schedule; a day the month lacks (31 in April) falls on its last day."""

    def __post_init__(self) -> None:
        if not self.days:
            msg = "a recurrence with no days would never fire"
            raise ValueError(msg)
        if not self.days <= EVERY_DAY:
            msg = f"weekdays must be 0-6, got {sorted(self.days)}"
            raise ValueError(msg)
        if self.at.tzinfo is not None:
            msg = "the time of day is wall-clock; the zone belongs to the schedule"
            raise ValueError(msg)
        if self.on is not None and self.month_day is not None:
            msg = "a schedule is either one date or a day of the month, not both"
            raise ValueError(msg)
        if self.month_day is not None and not 1 <= self.month_day <= MAX_MONTH_DAY:
            msg = f"the day of the month must be 1-31, got {self.month_day}"
            raise ValueError(msg)

    @property
    def is_one_time(self) -> bool:
        return self.on is not None

    @property
    def is_monthly(self) -> bool:
        return self.month_day is not None

    @property
    def kind(self) -> str:
        """once, monthly, daily, weekdays or weekly."""
        if self.is_one_time:
            return "once"
        if self.is_monthly:
            return "monthly"
        if self.days == EVERY_DAY:
            return "daily"
        return "weekdays" if self.days == WEEKDAYS else "weekly"

    def describe(self) -> str:
        when = self.at.strftime("%H:%M")
        if self.on is not None:
            return f"once on {self.on.day} {self.on.strftime('%b %Y')} at {when}"
        if self.month_day is not None:
            return f"monthly on day {self.month_day} at {when}"
        if self.days == EVERY_DAY:
            return f"every day at {when}"
        if self.days == WEEKDAYS:
            return f"weekdays at {when}"
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        chosen = " ".join(names[d] for d in sorted(self.days))
        return f"{chosen} at {when}"


def _local_instant(day: date, at: time, zone: ZoneInfo) -> datetime:
    """The instant a wall-clock time falls on, as UTC.

    Across a spring-forward gap the named wall time does not exist; zoneinfo
    resolves it to a real instant just after the jump, which is the closest
    honest answer to "wake me at 06:00" on a day where 06:00 was skipped.
    """
    return datetime.combine(day, at, tzinfo=zone).astimezone(UTC)


def following(after: datetime, rule: Recurrence, zone: ZoneInfo) -> datetime | None:
    """First instant strictly after `after` that satisfies the rule, in UTC.

    None only for a one-time schedule whose moment has passed: nothing more is due.
    Strictly after is what prevents a double fire: the same instant can be
    evaluated repeatedly and will never be returned twice.
    """
    if after.tzinfo is None:
        msg = "naive datetime: attach a timezone before scheduling"
        raise ValueError(msg)
    after_utc = after.astimezone(UTC)
    start = after_utc.astimezone(zone).date()

    if rule.on is not None:
        moment = _local_instant(rule.on, rule.at, zone)
        return moment if moment > after_utc else None
    if rule.month_day is not None:
        return _monthly(after_utc, start, rule, zone)

    for offset in range(_SEARCH_HORIZON_DAYS):
        day = start + timedelta(days=offset)
        if day.weekday() not in rule.days:
            continue
        candidate = _local_instant(day, rule.at, zone)
        if candidate > after_utc:
            return candidate

    msg = f"no occurrence within {_SEARCH_HORIZON_DAYS} days for {rule.describe()}"
    raise RuntimeError(msg)


def _monthly(after_utc: datetime, start: date, rule: Recurrence, zone: ZoneInfo) -> datetime:
    assert rule.month_day is not None  # noqa: S101 - the caller checked
    year, month = start.year, start.month
    for _ in range(_MONTHS_AHEAD):
        last = calendar.monthrange(year, month)[1]
        candidate = _local_instant(date(year, month, min(rule.month_day, last)), rule.at, zone)
        if candidate > after_utc:
            return candidate
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)  # noqa: PLR2004
    msg = f"no occurrence within {_MONTHS_AHEAD} months for {rule.describe()}"
    raise RuntimeError(msg)


def next_occurrence(after: datetime, rule: Recurrence, zone: ZoneInfo) -> datetime:
    """`following`, for a rule that always recurs; a spent one-time schedule is an error."""
    found = following(after, rule, zone)
    if found is None:
        msg = f"{rule.describe()} has no occurrence after {after.isoformat()}"
        raise RuntimeError(msg)
    return found


def occurrences_between(
    start: datetime, end: datetime, rule: Recurrence, zone: ZoneInfo
) -> list[datetime]:
    """Every occurrence in (start, end]. Used to report what was missed while down."""
    found: list[datetime] = []
    cursor = start
    while True:
        following_one = following(cursor, rule, zone)
        if following_one is None or following_one > end:
            return found
        cursor = following_one
        found.append(cursor)

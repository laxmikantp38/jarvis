"""A reminder said aloud, saved without asking a model.

"7 am", "tomorrow at 6:30 pm", "in 10 minutes", "every weekday 7:30 am" and the like are read
here and saved through `AlarmService`, so a reminder works even when every model is down. Wording
that is not fully understood is never guessed at: `NotUnderstood` sends it to the assistant.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from aos.app.scheduling.alarms import AlarmError
from aos.app.scheduling.routine_tools import DAY_NAMES, Day, clock_of, days_of, line_of
from aos.domain.scheduling.recurrence import EVERY_DAY, WEEKDAYS

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
NOON = 12
_DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?s?"
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_TIME = re.compile(r"\b(\d{1,2}(?:[:.]\d{2})?)\s*(am|pm)?(?![\w:.-])")
_REPEAT = re.compile(
    rf"\b(?:daily|(?:every|each)\s+(?:day|weekdays?|weekends?|{_DAY}(?:(?:\s*,\s*|\s+and\s+){_DAY})*)"
    r"|(?:on\s+)?(?:weekdays|weekends))\b"
)
_PART = re.compile(r"\b(?:in the |this )?(morning|afternoon|evening)\b|\b(?:at )?(night)\b")
_AMOUNT = r"(?:\d+|an?|one|half an?)"
_UNIT = r"(?:minutes?|mins?|hours?|hrs?)"
_SOON = re.compile(
    rf"(?:in|after)\s+({_AMOUNT})\s*({_UNIT})(?:\s+(?:and\s+)?(\d+)\s*(?:minutes?|mins?))?"
    rf"|({_AMOUNT})\s*({_UNIT})\s+(?:from now|later)"
)
_WAKE = re.compile(r"\b(?:wake|woken|call me|phone me|ring me)\b", re.IGNORECASE)
_CONDITION = re.compile(r"\b(?:if|unless)\b", re.IGNORECASE)


class NotUnderstood(ValueError):
    """The wording is beyond this reader: the assistant should handle it."""


@dataclass(frozen=True, slots=True)
class Saved:
    item: str
    already: bool
    note: str = ""


def when_of(said: str, now: datetime) -> dict[str, Any]:
    """His words for the time -> the schedule part of the alarm form, in his local time."""
    text = re.sub(r"\s+", " ", said.strip().lower()).strip(" .!")
    text = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", text).replace("o'clock", " ")
    soon = _soon(text, now)
    if soon is not None:
        return {"schedule": "once", "date": soon.date().isoformat(), "time": f"{soon:%H:%M}"}
    text = text.replace("everyday", "every day").replace("tonight", "today night")
    text = re.sub(r"\b(?:every|each) (morning|afternoon|evening|night)\b", r"every day \1", text)
    text = re.sub(r"\bnoon\b", "12 pm", text)
    text, repeat = _take(_REPEAT, text)
    day, text = (None, text) if repeat else _day_said(text, now.date())
    text, part = _take(_PART, text)
    text, clock = _take(_TIME, text)
    if not clock or re.sub(r"\b(?:at|on|by|ist)\b|[,\s]", "", text):
        raise NotUnderstood(said)
    at = _clock(clock, part)
    if repeat:
        return {"time": at, **_repeating(repeat)}
    return {"schedule": "once", "time": at, "date": _date(day, at, now).isoformat()}


def _take(pattern: re.Pattern[str], text: str) -> tuple[str, str]:
    """The text without the first match, and the match ('' when there is none)."""
    found = pattern.search(text)
    if not found:
        return text, ""
    return f"{text[: found.start()]} {text[found.end() :]}", found[0].strip()


def _soon(text: str, now: datetime) -> datetime | None:
    if text in {"now", "right now"}:
        minutes = 1
    elif found := _SOON.fullmatch(text):
        amount, unit = found[1] or found[4], found[2] or found[5]
        each = 60 if unit.startswith("h") else 1
        if amount.startswith("half"):
            if each == 1:
                return None
            minutes = 30
        else:
            minutes = (int(amount) if amount.isdigit() else 1) * each
        minutes += int(found[3] or 0)
    else:
        return None
    if not 0 < minutes <= 7 * 24 * 60:
        return None
    due = now + timedelta(minutes=minutes)
    # Alarms go off on whole minutes: round up, never early.
    return due.replace(second=0, microsecond=0) + timedelta(
        minutes=1 if due.second or due.microsecond else 0
    )


@dataclass(frozen=True, slots=True)
class _Said:
    on: date
    weekly: bool = False
    """A weekday name: when its time has passed today, next week's is meant."""


def _day_said(text: str, today: date) -> tuple[_Said | None, str]:
    for words, ahead in (("day after tomorrow", 2), ("tomorrow", 1), ("today", 0)):
        rest, found = _take(re.compile(rf"\b(?:the )?{words}\b"), text)
        if found:
            return _Said(today + timedelta(days=ahead)), rest
    rest, found = _take(re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), text)
    if found:
        try:
            return _Said(date.fromisoformat(found)), rest
        except ValueError as bad:
            raise NotUnderstood(text) from bad
    for shape in (
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({_MONTH})(?: (\d{{4}}))?\b",
        rf"\b({_MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?\b(?![:.]\d| ?[ap]m)(?:,? (\d{{4}})\b)?",
    ):
        match = re.search(shape, text)
        if match:
            rest = f"{text[: match.start()]} {text[match.end() :]}"
            number, month = (match[1], match[2]) if match[1].isdigit() else (match[2], match[1])
            return _Said(_calendar(int(number), month, match[3], today)), rest
    rest, found = _take(re.compile(rf"\b{_DAY}\b"), text)
    if found:
        ahead = (DAY_NAMES.index(found[:3]) - today.weekday()) % 7
        return _Said(today + timedelta(days=ahead), weekly=True), rest
    return None, text


def _calendar(number: int, month: str, year: str | None, today: date) -> date:
    try:
        on = date(int(year or today.year), MONTHS.index(month[:3]) + 1, number)
        return on if year or on >= today else on.replace(year=today.year + 1)
    except ValueError as bad:
        msg = "That date does not exist."
        raise AlarmError(msg) from bad


def _clock(said: str, part: str) -> str:
    """HH:MM; a time that could be morning or evening is asked about, not guessed."""
    if said.endswith(("am", "pm")):
        return clock_of(said)
    hour = int(re.split(r"[:.]", said)[0])
    if said.startswith("0") or not 1 <= hour <= NOON:
        return clock_of(said)
    if "morning" in part:
        return clock_of(f"{said} am")
    if "afternoon" in part or "evening" in part:
        return clock_of(f"{said} pm")
    if "night" in part and hour != NOON and hour >= 6:  # noqa: PLR2004 - 6 to 11 at night
        return clock_of(f"{said} pm")
    msg = f"Ask him whether he means {said} in the morning or in the evening."
    raise AlarmError(msg)


def _repeating(said: str) -> dict[str, Any]:
    words = re.sub(r"\b(?:every|each|on)\b", "", said).strip()
    days = EVERY_DAY if words in {"day", "daily"} else days_of(words)
    if days == EVERY_DAY:
        return {"schedule": "daily"}
    if days == WEEKDAYS:
        return {"schedule": "weekdays"}
    return {"schedule": "weekly", "days": sorted(days)}


def _date(said: _Said | None, at: str, now: datetime) -> date:
    passed = at <= f"{now:%H:%M}"
    if said is None:  # "7 am" said at night is the next 7 am; the reply names the date
        return now.date() + timedelta(days=1 if passed else 0)
    if said.weekly and passed and said.on == now.date():
        return said.on + timedelta(days=7)
    return said.on


def save_spoken(day: Day, text: str, when: str, call: bool = False) -> Saved:
    """Save it and read it back. The same reminder asked for twice is kept once."""
    schedule = when_of(when, day.now().astimezone(day.zone))
    deliver = "call" if call or _WAKE.search(text) else "voice"
    note = (
        "it goes off at that time whatever happens: the condition he gave is not checked, tell him"
        if _CONDITION.search(text)
        else ""
    )
    for view in day.views():
        if _same(view, text, schedule, deliver):
            return Saved(line_of(view), already=True, note=note)
    made = day.alarms.create({"title": text.strip(), "deliver": deliver, **schedule})
    return Saved(line_of(day.alarms.view(made)), already=False, note=note)


def _same(view: Mapping[str, Any], text: str, schedule: Mapping[str, Any], deliver: str) -> bool:
    rule = view["schedule"]
    return bool(
        view["enabled"]
        and view["next_due_at"]
        and view["title"].lower() == text.strip().lower()
        and view["deliver"] == deliver
        and rule["type"] == schedule["schedule"]
        and rule["time"] == schedule["time"]
        and rule["date"] == schedule.get("date", "")
        and (rule["type"] != "weekly" or rule["days"] == schedule["days"])
    )

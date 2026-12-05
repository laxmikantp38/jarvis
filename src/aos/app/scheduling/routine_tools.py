"""The routine tools: the owner's alarms and reminders, read and changed through the alarm service.

They never write a trigger themselves. Every change goes through `AlarmService`, so the same
checks, the scheduler's lock and the same announcements apply as on the Alarms page. Each result
carries `status=done|failed` plus plain facts the assistant can say in her own words.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Any, Protocol

from aos.app.scheduling.alarms import AlarmError
from aos.domain.scheduling.recurrence import EVERY_DAY, WEEKDAYS
from aos.domain.scheduling.trigger import Trigger
from aos.ports.execution import Tool, ToolResult

DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKEND = frozenset({5, 6})
SHOWN = 30
"""The most items one list carries."""
_CLOCK = re.compile(r"^(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?$")


class Alarms(Protocol):
    """The part of the alarm service the routine tools use."""

    def all(self) -> list[Trigger]: ...

    def view(self, trigger: Trigger) -> dict[str, Any]: ...

    def create(self, body: Mapping[str, Any]) -> Trigger: ...

    def update(self, key: str, body: Mapping[str, Any]) -> Trigger: ...

    def set_enabled(self, key: str, enabled: bool) -> Trigger: ...

    def snooze(self, key: str, minutes: int) -> Trigger: ...

    def delete(self, key: str) -> None: ...


@dataclass(frozen=True)
class Day:
    """What every routine tool shares: the service, his zone, the clock and the waiting count."""

    alarms: Alarms
    zone: tzinfo
    now: Callable[[], datetime]
    waiting: Callable[[], int] | None = None
    """How many approvals are waiting on him; None when it cannot be known."""

    def today(self) -> date:
        return self.now().astimezone(self.zone).date()

    def views(self) -> list[dict[str, Any]]:
        return [self.alarms.view(t) for t in self.alarms.all()]

    def find(self, wanted: str) -> dict[str, Any]:
        """One item by key or title; LookupError naming the items when it is unknown or unclear."""
        views = self.views()
        text = wanted.strip().lower()
        if not text:
            raise LookupError(_unknown("Say which item.", views))
        for test in (
            lambda v: v["key"].lower() == text or v["title"].lower() == text,
            lambda v: v["title"].lower().startswith(text),
            lambda v: text in v["title"].lower() or text in v["key"].lower(),
        ):
            found = [v for v in views if test(v)]
            if len(found) == 1:
                return found[0]
            if len(found) > 1:
                raise LookupError(_unknown(f"More than one item matches '{wanted}'.", found))
        raise LookupError(_unknown(f"There is no routine item called '{wanted}'.", views))


def line_of(view: Mapping[str, Any]) -> str:
    """One item as a line: title, key, schedule and when it next goes off."""
    if not view["enabled"]:
        when = "switched off"
    elif view["state"] == "ringing":
        when = "ringing now"
    elif view["state"] == "snoozed":
        when = f"snoozed, next {view['next_local']}"
    else:
        when = f"next {view['next_local']}" if view["next_local"] else "nothing more due"
    how = {"voice": ", as a voice note", "call": ", by a call"}.get(view.get("deliver", ""), "")
    return f"{view['title']} [{view['key']}]: {view['describe']}, {when}{how}"


def _unknown(first: str, views: list[dict[str, Any]]) -> str:
    return f"{first} The items are: {_names(views)}."


def _done(**facts: str) -> ToolResult:
    return ToolResult(ok=True, outputs={"status": "done", **facts})


def _failed(reason: str, stage: str = "routine", **facts: str) -> ToolResult:
    return ToolResult(
        ok=False, error=reason, stage=stage, outputs={"status": "failed", "reason": reason, **facts}
    )


def clock_of(text: str) -> str:
    """'17:00', '5 pm', '5:30pm' or '8' -> 'HH:MM'; AlarmError when it is not a time."""
    plain = text.strip().lower().replace("a.m.", "am").replace("p.m.", "pm")
    found = _CLOCK.match(plain)
    if not found:
        msg = "Give the time as hours and minutes, like 17:00 or 5 pm."
        raise AlarmError(msg)
    hour, minute, half = int(found[1]), int(found[2] or 0), found[3] or ""
    if half:
        if not 1 <= hour <= 12:  # noqa: PLR2004 - a 12-hour clock
            msg = "With am or pm the hour runs from 1 to 12."
            raise AlarmError(msg)
        hour = hour % 12 + (12 if half == "pm" else 0)
    if hour > 23 or minute > 59:  # noqa: PLR2004 - a 24-hour clock
        msg = "That is not a time of day."
        raise AlarmError(msg)
    return f"{hour:02d}:{minute:02d}"


def days_of(text: str) -> frozenset[int]:
    """'daily', 'weekdays', 'weekends', 'mon,wed,fri' or 'tue-sat' -> weekday numbers."""
    words = text.strip().lower().replace("every day", "daily").replace("everyday", "daily")
    if words in {"daily", "all", "every"}:
        return EVERY_DAY
    if words in {"weekdays", "weekday"}:
        return WEEKDAYS
    if words in {"weekends", "weekend"}:
        return WEEKEND
    days: set[int] = set()
    for part in re.split(r"[,\s]+(?:and\s+)?", words):
        if not part or part == "and":
            continue
        ends = part.split("-")
        if len(ends) == 2:  # noqa: PLR2004 - a range like tue-sat
            start, end = _day(ends[0]), _day(ends[1])
            days.update((start + i) % 7 for i in range((end - start) % 7 + 1))
        else:
            days.add(_day(part))
    if not days:
        msg = "Give the days as daily, weekdays, weekends, or names like mon,wed or tue-sat."
        raise AlarmError(msg)
    return frozenset(days)


def _day(word: str) -> int:
    word = word.strip()
    if word.isdigit() and int(word) <= 6:  # noqa: PLR2004 - 0 Monday to 6 Sunday
        return int(word)
    for number, name in enumerate(DAY_NAMES):
        if word.startswith(name):
            return number
    msg = f"'{word}' is not a day of the week."
    raise AlarmError(msg)


def _schedule(days: frozenset[int]) -> dict[str, Any]:
    if days == EVERY_DAY:
        return {"schedule": "daily"}
    if days == WEEKDAYS:
        return {"schedule": "weekdays"}
    return {"schedule": "weekly", "days": sorted(days)}


def _body_of(view: Mapping[str, Any]) -> dict[str, Any]:
    """An item's view back into the alarm form, so an edit changes only what was asked."""
    rule = view["schedule"]
    return {
        "title": view["title"],
        "body": view["body"],
        "schedule": rule["type"],
        "time": rule["time"],
        "date": rule["date"],
        "days": rule["days"],
        "month_day": rule["month_day"],
        "channel": view["channel"],
        "deliver": view.get("deliver", "text"),
        "critical": view["critical"],
        "kind": view["kind"],
        "enabled": view["enabled"],
    }


@dataclass(frozen=True)
class RoutineList:
    day: Day

    @property
    def name(self) -> str:
        return "routine.list"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        views = self.day.views()
        now = self.day.now().astimezone(self.day.zone)
        facts = {
            "items": "\n".join(line_of(v) for v in views[:SHOWN]) or "no routine items yet",
            "count": str(len(views)),
            "now": f"{now:%a} {now.day} {now:%b}, {now:%H:%M}",
            "zone": str(getattr(self.day.zone, "key", self.day.zone)),
        }
        if self.day.waiting is not None:
            facts["approvals_waiting"] = str(self.day.waiting())
        return _done(**facts)


@dataclass(frozen=True)
class RoutineNext:
    day: Day

    @property
    def name(self) -> str:
        return "routine.next"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        coming = [v for v in self.day.views() if v["enabled"] and v["next_due_at"]]
        if not coming:
            return _done(next="no alarms or reminders are scheduled", count="0")
        first = coming[0]
        facts = {"next": line_of(first), "title": first["title"], "at": first["next_local"]}
        if len(coming) > 1:
            facts["then"] = "\n".join(line_of(v) for v in coming[1:3])
        return _done(**facts)


@dataclass(frozen=True)
class RoutineAdd:
    day: Day

    @property
    def name(self) -> str:
        return "routine.add"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        title = inputs.get("title", "").strip()
        try:
            at = clock_of(inputs.get("time", ""))
            body: dict[str, Any] = {
                "title": title,
                "body": inputs.get("note", "").strip() or title,
                "time": at,
                "channel": inputs.get("channel", "").strip() or None,
                "deliver": inputs.get("deliver", "").strip() or None,
            }
            on = inputs.get("date", "").strip()
            days = inputs.get("days", "").strip()
            if days and not on:
                body |= _schedule(days_of(days))
            else:
                body |= {"schedule": "once", "date": on or self.day.today().isoformat()}
            made = self.day.alarms.create(body)
        except AlarmError as refusal:
            if "already passed" in str(refusal) and not inputs.get("date", "").strip():
                tomorrow = (self.day.today() + timedelta(days=1)).isoformat()
                return _failed(
                    f"{at} has already passed today. Ask him whether he means tomorrow.",
                    tomorrow=tomorrow,
                )
            return _failed(str(refusal), stage="inputs")
        view = self.day.alarms.view(made)
        return ToolResult(
            ok=True,
            outputs={"status": "done", "item": line_of(view), "key": made.key},
            landed=(f"routine item {made.key}",),
        )


def _edited(body: dict[str, Any], at: str, days: str, deliver: str) -> dict[str, Any]:
    """The form with only the asked-for time, days and delivery changed."""
    if at:
        body["time"] = clock_of(at)
    if days:
        body |= _schedule(days_of(days))
    if deliver:
        body["deliver"] = deliver
    return body


@dataclass(frozen=True)
class RoutineChange:
    day: Day

    @property
    def name(self) -> str:
        return "routine.change"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            view = self.day.find(inputs.get("item", ""))
        except LookupError as unknown:
            return _failed(str(unknown), stage="inputs", items=_names(self.day.views()))
        at, days = inputs.get("time", "").strip(), inputs.get("days", "").strip()
        enabled = inputs.get("enabled", "").strip().lower()
        deliver = inputs.get("deliver", "").strip().lower()
        try:
            if enabled and enabled not in {"true", "false", "on", "off"}:
                msg = "enabled must be true or false."
                raise AlarmError(msg)
            on = enabled in {"true", "on"} if enabled else None
            if not at and not days and not deliver:
                if on is None:
                    msg = "Say what to change: time, days, enabled or deliver."
                    raise AlarmError(msg)
                changed = self.day.alarms.set_enabled(view["key"], on)
            else:
                body = _edited(_body_of(view), at, days, deliver)
                if on is not None:
                    body["enabled"] = on
                changed = self.day.alarms.update(view["key"], body)
        except AlarmError as refusal:
            return _failed(str(refusal), stage="inputs")
        except LookupError as gone:
            return _failed(str(gone), stage="inputs")
        after = self.day.alarms.view(changed)
        return ToolResult(
            ok=True,
            outputs={"status": "done", "item": line_of(after), "was": line_of(view)},
            landed=(f"routine item {changed.key} changed",),
        )


@dataclass(frozen=True)
class RoutineSnooze:
    day: Day

    @property
    def name(self) -> str:
        return "routine.snooze"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        wanted = inputs.get("minutes", "").strip() or "10"
        if not wanted.isdigit():
            return _failed("minutes must be a number.", stage="inputs")
        try:
            view = self.day.find(inputs.get("item", ""))
            snoozed = self.day.alarms.snooze(view["key"], int(wanted))
        except LookupError as unknown:
            return _failed(str(unknown), stage="inputs")
        except AlarmError as refusal:
            return _failed(str(refusal), stage="inputs")
        until = snoozed.snooze_until.astimezone(self.day.zone) if snoozed.snooze_until else None
        return ToolResult(
            ok=True,
            outputs={
                "status": "done",
                "item": snoozed.title,
                "until": f"{until:%H:%M}" if until else "",
            },
            landed=(f"routine item {snoozed.key} snoozed",),
        )


@dataclass(frozen=True)
class RoutineRemove:
    day: Day

    @property
    def name(self) -> str:
        return "routine.remove"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            view = self.day.find(inputs.get("item", ""))
            self.day.alarms.delete(view["key"])
        except LookupError as unknown:
            return _failed(str(unknown), stage="inputs")
        except AlarmError as refusal:
            return _failed(str(refusal), stage="inputs")
        return ToolResult(
            ok=True,
            outputs={"status": "done", "removed": view["title"], "key": view["key"]},
            landed=(f"routine item {view['key']} removed",),
        )


def _names(views: list[dict[str, Any]]) -> str:
    return ", ".join(f"{v['title']} [{v['key']}]" for v in views[:SHOWN]) or "none yet"


def routine_tools(day: Day) -> list[Tool]:
    """The six routine tools over one shared day."""
    return [
        RoutineList(day),
        RoutineNext(day),
        RoutineAdd(day),
        RoutineChange(day),
        RoutineSnooze(day),
        RoutineRemove(day),
    ]

"""A reminder said aloud is read and saved with no model; unclear wording is never guessed."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.model.nvidia import _to_openai
from aos.app.scheduling.alarms import AlarmError, AlarmService
from aos.app.scheduling.routine_tools import Day
from aos.app.scheduling.spoken import NotUnderstood, save_spoken, when_of

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 27, 14, 30, 20, tzinfo=IST)  # a Sunday


@pytest.mark.parametrize(
    ("said", "on", "at"),
    [
        ("5 pm", "2026-12-27", "17:00"),
        ("at 5:30 p.m.", "2026-12-27", "17:30"),
        ("7:00 am", "2026-12-28", "07:00"),  # passed today: the next one
        ("17:45", "2026-12-27", "17:45"),
        ("tomorrow at 6:30 am", "2026-12-28", "06:30"),
        ("6:30 tomorrow morning", "2026-12-28", "06:30"),
        ("tonight at 9", "2026-12-27", "21:00"),
        ("8 in the evening", "2026-12-27", "20:00"),
        ("day after tomorrow 12 pm", "2026-12-29", "12:00"),
        ("monday 5 pm", "2026-12-28", "17:00"),
        ("sunday 9 am", "2027-01-03", "09:00"),
        ("2026-12-30 07:15", "2026-12-30", "07:15"),
        ("5 january at 10 am", "2027-01-05", "10:00"),
        ("december 31 11 pm", "2026-12-31", "23:00"),
        ("december 31st, 2026 at 11 pm", "2026-12-31", "23:00"),
        ("in 10 minutes", "2026-12-27", "14:41"),
        ("in an hour", "2026-12-27", "15:31"),
        ("after half an hour", "2026-12-27", "15:01"),
        ("in 1 hour and 30 minutes", "2026-12-27", "16:01"),
        ("in 10 hours", "2026-12-28", "00:31"),
        ("now", "2026-12-27", "14:32"),
    ],
)
def test_one_time_wordings(said: str, on: str, at: str) -> None:
    assert when_of(said, NOW) == {"schedule": "once", "date": on, "time": at}


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("every day 7:30 am", {"schedule": "daily", "time": "07:30"}),
        ("daily at 6 pm", {"schedule": "daily", "time": "18:00"}),
        ("every morning at 7", {"schedule": "daily", "time": "07:00"}),
        ("weekdays 9 am", {"schedule": "weekdays", "time": "09:00"}),
        (
            "every monday and thursday at 8 pm",
            {"schedule": "weekly", "time": "20:00", "days": [0, 3]},
        ),
        ("every weekend 10 am", {"schedule": "weekly", "time": "10:00", "days": [5, 6]}),
    ],
)
def test_repeating_wordings(said: str, expected: dict[str, Any]) -> None:
    assert when_of(said, NOW) == expected


@pytest.mark.parametrize(
    "said",
    [
        "",
        "later",
        "7 am if I am not awake",
        "5 pm and 6 pm",
        "every 2 hours",
        "in 0 minutes",
        "monday or tuesday 5 pm",
        "7 am every other day",
        "last friday of the month 5 pm",
    ],
)
def test_unclear_wording_is_left_to_the_assistant(said: str) -> None:
    with pytest.raises(NotUnderstood):
        when_of(said, NOW)


@pytest.mark.parametrize(
    "said", ["at 7", "tomorrow 8", "every day 7:30", "13 pm", "30 february 5 pm"]
)
def test_an_unclear_or_impossible_time_is_refused_with_a_sentence(said: str) -> None:
    with pytest.raises(AlarmError):
        when_of(said, NOW)


class Triggers:
    def __init__(self) -> None:
        self.kept: dict[str, Any] = {}

    def all(self) -> list[Any]:
        return list(self.kept.values())

    def get(self, key: str) -> Any:
        return self.kept.get(key)

    def save(self, trigger: Any) -> None:
        self.kept[trigger.key] = trigger

    def delete(self, key: str) -> None:
        self.kept.pop(key, None)


def test_it_is_saved_once_and_read_back() -> None:
    store = Triggers()
    day = Day(AlarmService(store, IST, lambda: NOW), IST, lambda: NOW)  # type: ignore[arg-type]
    first = save_spoken(day, "Drink water", "5 pm")
    again = save_spoken(day, "drink water", "today 5 pm")
    assert "Sun 27 Dec, 17:00" in first.item and not first.already
    assert again.already and len(store.kept) == 1
    assert store.all()[0].deliver.value == "voice"


def test_waking_is_a_call_and_a_condition_is_owned_up_to() -> None:
    store = Triggers()
    day = Day(AlarmService(store, IST, lambda: NOW), IST, lambda: NOW)  # type: ignore[arg-type]
    saved = save_spoken(day, "Wake up (call if not awake by 6:30)", "7:00 am")
    assert store.all()[0].deliver.value == "call"
    assert "not checked" in saved.note
    save_spoken(day, "call the CA", "5 pm")
    save_spoken(day, "check the oven", "5 pm", call=True)
    kinds = {t.title: t.deliver.value for t in store.all()}
    assert kinds["call the CA"] == "voice" and kinds["check the oven"] == "call"


def test_a_time_already_passed_today_is_refused() -> None:
    store = Triggers()
    day = Day(AlarmService(store, IST, lambda: NOW), IST, lambda: NOW)  # type: ignore[arg-type]
    with pytest.raises(AlarmError):
        save_spoken(day, "tea", "today 9 am")
    assert not store.kept


def test_a_tool_call_without_text_is_never_sent_as_null() -> None:
    call = {"type": "tool_use", "id": "c1", "name": "routine.add", "input": {}}
    sent = _to_openai([{"role": "assistant", "content": [call]}], "")
    assert sent[0]["content"] == "" and sent[0]["tool_calls"]

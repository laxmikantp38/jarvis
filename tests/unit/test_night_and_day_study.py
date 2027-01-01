"""Learning at night without a sound, from the owner's own days, and the watch on the shop."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.system.growth_settings import GrowthSettings
from aos.app.growth import day_study, reading
from aos.app.growth.learning import Discussion, LearningError, Notebook, StudyTime
from aos.app.growth.shop_watch import ShopWatch
from aos.app.growth.study_fields import CHIEF, FIELDS
from aos.domain.team.conversation import ASSISTANT, OWNER, Message
from aos.entrypoints.service.growth_wiring import shop_watches

ZONE = ZoneInfo("Asia/Kolkata")
NOON = datetime(2027, 1, 4, 6, 30, tzinfo=UTC)  # 12:00 in India
NIGHT = datetime(2027, 1, 3, 20, 30, tzinfo=UTC)  # 02:00 in India, the same day


def study(tmp_path: Path, **more: object) -> tuple[StudyTime, list[tuple[str, str, str]]]:
    jobs: list[tuple[str, str, str]] = []
    made = StudyTime(
        Notebook(tmp_path / "learning.json"),
        lambda who, brief, title: jobs.append((who, brief, title)),
        lambda: NIGHT - timedelta(hours=1),
        ZONE,
        **more,  # type: ignore[arg-type]
    )
    return made, jobs


def test_the_night_has_its_own_count_and_messages_nobody(tmp_path: Path) -> None:
    made, jobs = study(tmp_path, per_day=1, night_per_day=1)
    assert made.run_if_due(NIGHT)
    assert "message nobody" in jobs[0][1]
    assert not made.run_if_due(NIGHT + timedelta(hours=2))
    assert made.run_if_due(NOON), "the day's own study is still free"
    assert "message nobody" not in jobs[1][1]
    assert not made.run_if_due(NOON + timedelta(hours=3))


def test_no_night_study_unless_it_is_asked_for(tmp_path: Path) -> None:
    made, jobs = study(tmp_path)
    assert not made.run_if_due(NIGHT)
    assert jobs == []


def test_once_a_day_the_chief_learns_from_what_he_said(tmp_path: Path) -> None:
    lines = [f"Mon 10:0{n} make the reel again" for n in range(5)]
    made, jobs = study(tmp_path, talk=lambda: lines)
    assert made.run_if_due(NOON)
    assert jobs[0][0] == CHIEF
    assert lines[0] in jobs[0][1]
    assert made.run_if_due(NOON + timedelta(hours=2))
    assert jobs[1][2] != day_study.TITLE


def test_too_few_lines_are_no_study(tmp_path: Path) -> None:
    made, jobs = study(tmp_path, talk=lambda: ["Mon 10:00 hi"])
    assert made.run_if_due(NOON)
    assert jobs[0][2] != day_study.TITLE


def test_his_lines_only_the_latest_and_each_once() -> None:
    def line(text: str, days: float = 0, speaker: str = OWNER) -> Message:
        return Message(CHIEF, speaker, text, NOON - timedelta(days=days))

    kept = {
        CHIEF: [line("too old", 9), line("make a reel", 1), line("done, sir", 0, ASSISTANT)],
        "growth": [line("make a reel", 1), line("how are sales", 0)],
    }
    found = day_study.owner_lines(lambda key, _b, _n: (kept[key], False), kept, NOON, ZONE)
    assert found[-1].startswith("Mon 12:00 "), "in the owner's own time"
    assert [f.split(" ", 2)[2] for f in found] == ["make a reel", "how are sales"]


def test_no_idea_is_brought_while_he_sleeps(tmp_path: Path) -> None:
    went: list[str] = []
    clock = {"now": NIGHT}
    talk = Discussion(
        Notebook(tmp_path / "learning.json"), lambda: clock["now"], ZONE, lambda: False,
        lambda text, who: went.append(text), lambda text, who: went.append(text),
    )  # fmt: skip
    idea = {"title": "One button", "idea": "x", "why": "y", "source": day_study.SOURCE}
    with pytest.raises(LearningError, match="sleeps"):
        talk.bring(**idea)
    with pytest.raises(LearningError, match="sleeps"):
        talk.bring_plan("a", "b", "c")
    clock["now"] = NOON
    talk.bring(**idea)
    assert len(went) == 1
    assert talk.awake[0] >= time(6)


def test_the_picked_articles_come_once_and_belong_to_a_field() -> None:
    assert set(reading.READING) <= set(FIELDS)
    first = reading.unread("producer", [])
    assert len(first) == reading.AT_ONCE
    rest = reading.unread("producer", [i.link for i in first])
    assert not {i.link for i in first} & {i.link for i in rest}
    links = [i.link for items in reading.READING.values() for i in items]
    assert len(links) == len(set(links))
    assert all(link.startswith("https://") for link in links)


def watch(answers: list[str | None]) -> tuple[ShopWatch, list[str]]:
    told: list[str] = []

    def look(_host: str) -> str:
        answer = answers.pop(0)
        if answer is None:
            raise OSError("offline")
        return answer

    return ShopWatch("shop.example", look, told.append, ZONE), told


def test_a_closed_shop_is_told_once_and_once_when_it_is_back() -> None:
    made, told = watch(["", "error 502", "error 502", "error 502", "", ""])
    for n in range(6):
        assert made.run_if_due(NOON + timedelta(minutes=5 * n))
    assert len(told) == 2
    assert "down since 12:05 (error 502)" in told[0]
    assert "open again, after about 15 minutes" in told[1]


def test_a_short_restart_and_our_own_lost_line_are_no_alarm() -> None:
    made, told = watch(["error 502", "", None, None, None, ""])
    for n in range(6):
        made.run_if_due(NOON + timedelta(minutes=5 * n))
    assert told == []


def test_the_shop_is_not_looked_at_more_often_than_every_five_minutes() -> None:
    made, _ = watch(["", ""])
    assert made.run_if_due(NOON)
    assert not made.run_if_due(NOON + timedelta(minutes=2))


def test_each_site_named_in_the_settings_has_its_own_watch() -> None:
    settings = SimpleNamespace(
        zone=ZONE,
        growth=GrowthSettings(
            api_base_url="https://shop.example/api", watch_also=["Second.example ", "shop.example"]
        ),
    )
    assert [w.host for w in shop_watches(settings, print)] == ["shop.example", "second.example"]
    settings.growth.watch_shop = False
    assert shop_watches(settings, print) == []

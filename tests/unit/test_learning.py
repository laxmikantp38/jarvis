"""Learning from others' marketing in free time, and bringing one idea where the owner is."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.web.market_watch import items_in, market
from aos.app.execution.catalogue import build_registry
from aos.app.growth.learning import (
    Discussion,
    Item,
    LearningError,
    Notebook,
    StudyTime,
    ranked,
)
from aos.app.growth.learning_tools import DiscussIdea, LookAtMarket
from aos.app.growth.study_fields import FIELDS
from aos.domain.team.learning import in_talk
from aos.domain.team.members import CHIEF, roster
from aos.ports.web import WebError

ZONE = ZoneInfo("Asia/Kolkata")
NOON = datetime(2027, 1, 4, 6, 30, tzinfo=UTC)  # 12:00 in India
LINK = "https://example.com/how-a-brand-grew"


def study(tmp_path: Path, **more):
    jobs: list[tuple[str, str, str]] = []
    free = {"since": NOON - timedelta(hours=1)}
    made = StudyTime(
        Notebook(tmp_path / "learning.json"),
        lambda who, brief, title: jobs.append((who, brief, title)),
        lambda: free["since"],
        ZONE,
        **more,
    )
    return made, jobs, free


def test_two_studies_a_day_apart_and_each_on_another_subject(tmp_path: Path) -> None:
    made, jobs, _ = study(tmp_path, per_day=2, gap=timedelta(hours=3))
    assert made.run_if_due(NOON)
    assert not made.run_if_due(NOON + timedelta(hours=1))
    assert made.run_if_due(NOON + timedelta(hours=4))
    assert not made.run_if_due(NOON + timedelta(hours=8))
    assert made.run_if_due(NOON + timedelta(days=1))
    assert [title for *_, title in jobs] == [
        f"Learning - {s}" for s, _ in FIELDS[CHIEF].subjects[:3]
    ]


def test_never_while_there_is_work_or_outside_the_hours(tmp_path: Path) -> None:
    made, jobs, free = study(tmp_path)
    free["since"] = None
    assert not made.run_if_due(NOON)
    free["since"] = NOON - timedelta(minutes=2)
    assert not made.run_if_due(NOON)
    free["since"] = NOON - timedelta(days=1)
    assert not made.run_if_due(NOON.replace(hour=20))  # 01:30 at night
    made.paused = lambda: True
    assert not made.run_if_due(NOON)
    assert jobs == []


def test_a_study_that_failed_is_done_again_but_not_for_ever(tmp_path: Path) -> None:
    given: list[str] = []
    broken = {"now": True}

    def assign(who: str, brief: str, title: str) -> SimpleNamespace:
        given.append(title)
        return SimpleNamespace(id=f"job{len(given)}")

    made = StudyTime(
        Notebook(tmp_path / "learning.json"), assign, lambda: NOON - timedelta(hours=1), ZONE,
        per_day=1, failed=lambda job_id: broken["now"],
    )  # fmt: skip
    assert made.run_if_due(NOON)
    assert not made.run_if_due(NOON + timedelta(minutes=5)), "the internet gets a moment"
    assert made.run_if_due(NOON + timedelta(minutes=25)), "though the day's studies are used up"
    broken["now"] = False
    assert not made.run_if_due(NOON + timedelta(hours=2)), "it worked, so nothing is repeated"
    broken["now"] = True
    assert made.run_if_due(NOON + timedelta(hours=3))
    assert not made.run_if_due(NOON + timedelta(hours=5)), "three times is enough"
    assert len(given) == 3
    assert len(set(given)) == 1
    assert made.run_if_due(NOON + timedelta(days=1))
    assert given[3] != given[0], "then the next subject"


def talk(tmp_path: Path, here: bool):
    went: list[tuple[str, str]] = []
    notebook = Notebook(tmp_path / "learning.json")
    notebook.saw([LINK])
    made = Discussion(
        notebook, lambda: NOON, ZONE, lambda: here,
        lambda text, who: went.append(("screen", text)),
        lambda text, who: went.append(("phone", text)), per_day=2,
    )  # fmt: skip
    return made, went


IDEA = {
    "title": "Customer twirl videos", "idea": "Ask five buyers for a ten second twirl.",
    "why": "A small brand did it and got more saves.", "source": LINK,
}  # fmt: skip


@pytest.mark.parametrize(("here", "where"), [(True, "screen"), (False, "phone")])
def test_an_idea_goes_where_he_is(tmp_path: Path, here: bool, where: str) -> None:
    made, went = talk(tmp_path, here)
    assert made.bring(**IDEA) == ("screen" if here else "telegram")
    assert went[0][0] == where
    assert "Customer twirl videos" in went[0][1]
    assert went[0][1].rstrip().endswith("?")
    assert len(went[0][1]) <= 500


def test_no_repeat_no_invented_source_and_a_daily_limit(tmp_path: Path) -> None:
    made, went = talk(tmp_path, here=False)
    with pytest.raises(LearningError, match="link"):
        made.bring(**{**IDEA, "source": "https://made.up/page"})
    with pytest.raises(LearningError, match="needs: why"):
        made.bring(**{**IDEA, "why": " "})
    made.bring(**IDEA)
    with pytest.raises(LearningError, match="already talked"):
        made.bring(**{**IDEA, "title": "customer TWIRL videos!"})
    with pytest.raises(LearningError, match="enough"):  # each one idea a day
        made.bring(**{**IDEA, "title": "Pinterest boards by occasion"})
    made.bring(**{**IDEA, "title": "Pinterest boards by occasion"}, who="manager")
    with pytest.raises(LearningError, match="enough"):
        made.bring(**{**IDEA, "title": "Third thing entirely"}, who="qa")
    assert len(went) == 2


def test_after_three_studies_the_gaps_and_a_plan_and_then_a_week_of_rest(tmp_path: Path) -> None:
    made, jobs, _ = study(tmp_path, per_day=1)
    for day in range(12):
        assert made.run_if_due(NOON + timedelta(days=day))
    plans = [n for n, (*_, title) in enumerate(jobs) if title.startswith("Marketing plan - ")]
    assert plans == [3, 10]
    assert "GAPS" in jobs[3][1]
    assert "learning.plan" in jobs[3][1]


def test_the_plan_is_short_kept_and_once_a_day(tmp_path: Path) -> None:
    made, went = talk(tmp_path, here=False)
    plan = {"gaps": "1. No customer videos", "plan": "Mon: ask 5 buyers - Meera",
            "measure": "saves per reel"}  # fmt: skip
    with pytest.raises(LearningError, match="at most 900"):
        made.bring_plan(**{**plan, "plan": "x" * 900})
    assert made.bring_plan(**plan) == "telegram"
    assert "No customer videos" in went[0][1]
    assert "ask 5 buyers" in made.notebook.read()["plan"]
    with pytest.raises(LearningError, match="today"):
        made.bring_plan(**plan)


RSS = """<rss><channel><title>Paper</title><item><title><![CDATA[Libas &amp; reels]]></title>
<link>https://a.example/1</link><description>&lt;p&gt;How it grew&lt;/p&gt;</description></item>
<item><title>Not safe</title><link>javascript:alert(1)</link></item></channel></rss>"""
ATOM = """<feed><entry><title>Atom one</title><link rel="alternate" href="https://b.example/2"/>
<summary>Short</summary></entry></feed>"""


def test_feeds_are_read_and_a_dead_source_is_left_out() -> None:
    assert items_in(RSS, "Paper") == [
        Item("Libas & reels", "https://a.example/1", "Paper", "How it grew")
    ]
    assert items_in(ATOM, "B")[0].link == "https://b.example/2"

    def read(url: str) -> str:
        if "afaqs" in url:
            return RSS
        raise ValueError("down")

    found = market("reels", read, lambda _q: [])
    assert [i.source for i in found["articles"]] == ["afaqs"]
    assert found["headlines"] == []
    with pytest.raises(WebError):
        market("reels", lambda _u: "", lambda _q: [])


def test_the_subject_comes_first_and_a_title_only_once() -> None:
    items = [Item("Bank news", "https://a", "x"), Item("Fashion reels", "https://b", "x"),
             Item("fashion REELS", "https://c", "y")]  # fmt: skip
    assert [i.link for i in ranked(items, "fashion reels")] == ["https://b", "https://a"]


def test_the_links_shown_are_the_ones_that_may_be_cited(tmp_path: Path) -> None:
    notebook = Notebook(tmp_path / "learning.json")
    found = {"articles": [Item("T", LINK, "x")], "headlines": [], "videos": []}
    look = LookAtMarket(lambda _q, _who: found, notebook)
    assert LINK in look.invoke({"query": "reels"}).outputs["articles"]
    assert notebook.read()["links"] == [LINK]
    assert not look.invoke({"query": ""}).ok


def test_the_chief_of_staff_holds_the_tools() -> None:
    chief = next(m for m in roster("Boss") if m.key == CHIEF)
    assert "learning." in chief.tools
    assert not in_talk(chief).holds("learning.market")  # only in a study: a talk stays light
    assert in_talk(chief).holds("team.delegate")
    for who in roster("Boss"):
        talking = in_talk(who)
        assert not [t for t in talking.tools if t.startswith("learning.")]
        assert set(talking.tools) <= set(who.tools)
        assert talking.brief == who.brief
    registry = build_registry()
    assert registry.get("learning.market").enabled
    assert registry.get("learning.discuss").enabled


def test_everybody_learns_their_own_field_in_turn(tmp_path: Path) -> None:
    team = roster("Boss")
    made, jobs, _ = study(tmp_path, members=tuple(m.key for m in team))
    for n in range(7):
        assert made.run_if_due(NOON + timedelta(minutes=76 * n))
    assert not made.run_if_due(NOON + timedelta(hours=9))
    assert sorted(who for who, *_ in jobs) == sorted(m.key for m in team)
    for who, brief, title in jobs:
        assert title.removeprefix("Learning - ") == FIELDS[who].subjects[0][0]
        assert f"project {FIELDS[who].project}" in brief
    for m in team:
        assert m.holds("learning.discuss")
        assert m.holds("web.fetch")
        assert m.may_work_in(FIELDS[m.key].project)


def test_an_idea_carries_the_name_of_who_brought_it(tmp_path: Path) -> None:
    made, went = talk(tmp_path, here=True)
    made.name_of = {"engineer": "Kiara"}.get
    assert DiscussIdea(made, lambda: "engineer").invoke(dict(IDEA)).ok
    assert "Kiara: Customer twirl videos" in went[0][1]
    assert made.notebook.read()["ideas"][0]["by"] == "engineer"

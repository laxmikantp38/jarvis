"""Mona, the owner's personal assistant: who she is, what she may touch, and her routine tools."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config

from aos.adapters.system.settings import Settings
from aos.app.ai.seeds import seed_lists
from aos.app.execution.catalogue import build_registry
from aos.app.intake.workspaces import read
from aos.app.scheduling.alarms import AlarmService
from aos.app.scheduling.routine import default_routine
from aos.app.scheduling.routine_tools import Day, clock_of, days_of, routine_tools
from aos.app.team import memory_tools
from aos.app.team.team import TeamError, _current_job
from aos.domain.execution.permission import Level
from aos.domain.team.members import ASSISTANT, CHIEF, HOME, roster
from aos.domain.team.personas import PERSONA_MAX, TEXTURE, persona_of
from aos.domain.work.project import Division
from aos.voice_app.wake import Person, direct_wakes, parse_wake
from tests.unit.test_alarms import Triggers
from tests.unit.test_durable_jobs import Desk, MemoryJobs, build
from tests.unit.test_durable_jobs import restore_agents as restore_agents  # noqa: PLC0414
from tests.unit.test_four_workspaces import Projects

ROOT = Path(__file__).resolve().parents[2]
CHIEF_NAME = "Zed"
TEAM = roster(CHIEF_NAME)
BY = {m.key: m for m in TEAM}
MONA = BY[ASSISTANT]
KOLKATA = ZoneInfo("Asia/Kolkata")
BUSINESS_MEMBERS = ("engineer", "qa", "manager", "producer")


# --- who she is ---------------------------------------------------------------------------------


def test_mona_sits_right_after_the_chief_as_personal_assistant() -> None:
    assert [m.key for m in TEAM][:2] == [CHIEF, ASSISTANT]
    assert len(TEAM) == 7
    assert (MONA.name, MONA.title) == ("Mona", "Personal Assistant")
    assert MONA.workspaces == (HOME,) and MONA.division is Division.PERSONAL


def test_her_tools_are_her_day_and_never_business_work() -> None:
    for tool in (
        "routine.list",
        "routine.add",
        "routine.remove",
        "memory.remember",
        "memory.recall",
        "team.delegate",
        "team.wait",
        "system.notify",
        "files.read",
    ):
        assert MONA.holds(tool), tool
    for tool in (
        "repo.run",
        "marketing.publish",
        "marketing.make_video",
        "shell.run",
        "files.write",
        "site.audit",
        "task.create",
        "system.powershell",
    ):
        assert not MONA.holds(tool), tool


def test_her_persona_says_sir_names_the_ceo_and_stays_short() -> None:
    persona = persona_of(ASSISTANT)
    assert len(persona) <= PERSONA_MAX
    assert "25+ years" in persona and "'sir'" in persona and "Hinglish" in persona
    assert "the Chief of Staff" in persona and CHIEF_NAME not in persona and CHIEF_NAME not in MONA.brief
    for name in ("Dev", "Ananya", "Meera", "Zoya"):
        assert name in persona
    assert TEXTURE in MONA.brief and "'aap'" in TEXTURE
    assert "never invent" in persona
    assert "team.delegate (member chief)" in MONA.brief


def test_the_chief_is_unchanged_and_male_in_the_voice() -> None:
    settings = Settings()
    assert settings.voice_app.voices["chief"] == "Charon"
    assert "Mona" not in persona_of(CHIEF)


# --- workspace isolation ------------------------------------------------------------------------


def test_only_mona_and_the_chief_work_in_personal() -> None:
    assert MONA.may_work_in(HOME) and BY[CHIEF].may_work_in(HOME)
    assert (
        not MONA.may_work_in("ghumr") and not MONA.may_work_in("") and not MONA.may_work_in("etu")
    )
    for key in BUSINESS_MEMBERS:
        assert not BY[key].may_work_in(HOME), key


def test_a_business_member_is_refused_her_memory() -> None:
    memory = SimpleNamespace(known=lambda p: SimpleNamespace(key=p))

    def may_work(member: str, project: str) -> bool:
        return BY[member].may_work_in(project)

    for key in BUSINESS_MEMBERS:
        tool = memory_tools.Remember(memory, lambda key=key: ("", key), may_work)  # type: ignore[arg-type,misc]
        refused = tool.invoke({"project": HOME, "text": "no calls before 10"})
        assert not refused.ok and refused.stage == "scope", key
        recall = memory_tools.Recall(memory, lambda key=key: ("", key), may_work)  # type: ignore[arg-type,misc]
        assert not recall.invoke({"project": HOME}).ok, key


def test_the_words_never_route_to_the_personal_workspace() -> None:
    projects = Projects().all()
    seen = read("my personal channel reel ideas", projects)
    assert seen.workspace == "etu"
    assert "Personal" not in read("plan an instagram campaign", projects).ask


@pytest.fixture
def team():  # type: ignore[no-untyped-def]
    built = build(MemoryJobs(), Desk())
    yield built
    built.shutdown()


def test_a_chat_with_her_lands_in_personal_and_meera_is_refused_there(team) -> None:  # type: ignore[no-untyped-def]
    assert team.talk(ASSISTANT, "what's my day?").project == HOME
    assert team.assign(ASSISTANT, "remind me at 5").project == HOME
    with pytest.raises(TeamError, match="does not work on personal"):
        team.talk("manager", "read his notes", project=HOME)
    with pytest.raises(TeamError):
        team.assign(ASSISTANT, "check the bazaar build", project="bazaar")


def test_business_she_hands_to_the_chief_leaves_her_workspace_behind(team) -> None:  # type: ignore[no-untyped-def]
    hers = team.assign(ASSISTANT, "check the bazaar build")
    token = _current_job.set(hers.id)
    try:
        handed = team.assign(CHIEF, "check the bazaar build", project="bazaar")
        plain = team.assign(CHIEF, "what is the CTO on?")
    finally:
        _current_job.reset(token)
    assert (handed.project, handed.parent) == ("bazaar", hers.id)
    assert plain.project == ""


# --- the routine tools --------------------------------------------------------------------------


def local(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=KOLKATA).astimezone(UTC)


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def rig(now: datetime, waiting: int = 2) -> tuple[dict[str, object], Triggers, Clock]:
    clock = Clock(now)
    repo = Triggers()
    service = AlarmService(repo, KOLKATA, clock)
    for trigger in default_routine():  # seeded the way the scheduler seeds them
        repo.save(service._scheduled(trigger, now, strict=False))
    day = Day(service, KOLKATA, clock, waiting=lambda: waiting)
    return {t.name: t for t in routine_tools(day)}, repo, clock


def test_the_catalogue_levels_follow_the_spec() -> None:
    registry = build_registry()
    levels = {s.name: s.level for s in registry.all() if s.name.startswith("routine.")}
    assert levels == {
        "routine.list": Level.OBSERVE,
        "routine.next": Level.OBSERVE,
        "routine.add": Level.SAFE,
        "routine.change": Level.SAFE,
        "routine.snooze": Level.OBSERVE,
        "routine.remove": Level.APPROVAL,
    }


def test_list_gives_every_item_in_his_zone_and_the_waiting_count() -> None:
    tools, _, _ = rig(local(7, 5, 0))  # a Monday, 05:00
    result = tools["routine.list"].invoke({})  # type: ignore[attr-defined]
    assert result.ok and result.outputs["status"] == "done"
    assert result.outputs["count"] == "4" and result.outputs["approvals_waiting"] == "2"
    assert "Morning [wake]: every day at 06:00, next Mon 7 Dec, 06:00" in result.outputs["items"]
    assert result.outputs["zone"] == "Asia/Kolkata"


def test_next_is_the_soonest_and_says_so_when_nothing_is_due() -> None:
    tools, repo, _ = rig(local(7, 7, 0))
    result = tools["routine.next"].invoke({})  # type: ignore[attr-defined]
    assert result.outputs["title"] == "Gym" and result.outputs["at"] == "Mon 7 Dec, 07:30"
    repo.by_key.clear()
    empty = tools["routine.next"].invoke({})  # type: ignore[attr-defined]
    assert empty.ok and "no alarms" in empty.outputs["next"]


def test_add_makes_a_one_off_today_and_asks_about_a_time_that_passed() -> None:
    tools, repo, clock = rig(local(7, 10, 0))
    made = tools["routine.add"].invoke({"title": "Call the CA", "time": "5 pm"})  # type: ignore[attr-defined]
    assert made.ok, made.error
    trigger = repo.by_key[made.outputs["key"]]
    assert trigger.recurrence.on is not None and trigger.recurrence.on.isoformat() == "2026-12-07"
    assert trigger.recurrence.at.strftime("%H:%M") == "17:00"
    clock.at = local(7, 18, 0)
    late = tools["routine.add"].invoke({"title": "Call the CA", "time": "17:00"})  # type: ignore[attr-defined]
    assert not late.ok and late.outputs["status"] == "failed"
    assert late.outputs["tomorrow"] == "2026-12-08" and "tomorrow" in late.error


def test_add_repeats_on_the_days_he_names() -> None:
    tools, repo, _ = rig(local(7, 10, 0))
    made = tools["routine.add"].invoke({"title": "Office", "time": "09:30", "days": "tue-sat"})  # type: ignore[attr-defined]
    assert made.ok
    assert repo.by_key[made.outputs["key"]].recurrence.days == frozenset({1, 2, 3, 4, 5})


def test_change_moves_gym_and_an_unknown_item_lists_the_items() -> None:
    tools, repo, _ = rig(local(7, 5, 0))
    moved = tools["routine.change"].invoke({"item": "gym", "time": "8"})  # type: ignore[attr-defined]
    assert moved.ok, moved.error
    assert repo.by_key["gym-leave"].recurrence.at.strftime("%H:%M") == "08:00"
    assert "07:30" in moved.outputs["was"] and "08:00" in moved.outputs["item"]
    unknown = tools["routine.change"].invoke({"item": "yoga", "time": "8"})  # type: ignore[attr-defined]
    assert not unknown.ok and "Gym [gym-leave]" in unknown.outputs["items"]
    off = tools["routine.change"].invoke({"item": "standup", "enabled": "false"})  # type: ignore[attr-defined]
    assert (
        off.ok
        and not repo.by_key["client-standup"].enabled
        and "switched off" in off.outputs["item"]
    )


def test_remove_refuses_the_starting_routine_and_removes_a_reminder() -> None:
    tools, repo, _ = rig(local(7, 10, 0))
    seeded = tools["routine.remove"].invoke({"item": "gym"})  # type: ignore[attr-defined]
    assert not seeded.ok and "Turn it off instead" in seeded.error and "gym-leave" in repo.by_key
    made = tools["routine.add"].invoke({"title": "Call the CA", "time": "17:00"})  # type: ignore[attr-defined]
    gone = tools["routine.remove"].invoke({"item": "call the ca"})  # type: ignore[attr-defined]
    assert gone.ok and made.outputs["key"] not in repo.by_key


def test_snooze_only_snoozes_a_ringing_alarm() -> None:
    tools, repo, clock = rig(local(7, 5, 0))
    quiet = tools["routine.snooze"].invoke({"item": "morning"})  # type: ignore[attr-defined]
    assert not quiet.ok and "not ringing" in quiet.error
    repo.save(replace(repo.by_key["wake"], last_fired_at=local(7, 6, 0)))
    clock.at = local(7, 6, 1)
    snoozed = tools["routine.snooze"].invoke({"item": "wake", "minutes": "10"})  # type: ignore[attr-defined]
    assert snoozed.ok, snoozed.error
    assert snoozed.outputs["until"] == "06:11"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("17:00", "17:00"),
        ("5 pm", "17:00"),
        ("5:30pm", "17:30"),
        ("8", "08:00"),
        ("12 am", "00:00"),
        ("12 p.m.", "12:00"),
        ("06.45", "06:45"),
    ],
)
def test_times_are_read_the_way_he_says_them(text: str, want: str) -> None:
    assert clock_of(text) == want


def test_days_are_read_the_way_he_says_them() -> None:
    assert days_of("daily") == frozenset(range(7))
    assert days_of("weekdays") == frozenset(range(5))
    assert days_of("mon, wed and fri") == frozenset({0, 2, 4})
    assert days_of("sat-mon") == frozenset({5, 6, 0})


# --- models, voice and the migration ------------------------------------------------------------


def test_her_model_list_is_seeded_like_the_chiefs() -> None:
    lists = seed_lists()
    assert lists[ASSISTANT] == lists[CHIEF]


def test_her_voice_is_female_and_her_name_wakes_her() -> None:
    settings = Settings()
    assert settings.voice_app.voices[ASSISTANT] == "Despina"
    assert settings.voice.members[ASSISTANT] == "EXAVITQu4vr4xnSDxMaL"
    assert settings.voice_app.wake_names == {"mona": ASSISTANT}
    people = [Person(m.key, m.name, m.title) for m in TEAM]
    usable, ignored = direct_wakes(settings.voice_app.wake_names, people, CHIEF_NAME)
    assert usable == {"mona": ASSISTANT} and not ignored
    wake = parse_wake("Mona, what's my day?", CHIEF_NAME, people, direct=usable)
    assert wake is not None and wake.member == ASSISTANT
    team = parse_wake(f"{CHIEF_NAME} team Mona, what's next", CHIEF_NAME, people, direct=usable)
    assert team is not None and team.member == ASSISTANT
    chief = parse_wake(f"{CHIEF_NAME}, status", CHIEF_NAME, people, direct=usable)
    assert chief is not None and chief.member == CHIEF


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, Config]]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0027")
    yield database, config


def test_the_migration_adds_personal_and_copies_the_chiefs_list(
    database: tuple[Path, Config],
) -> None:
    path, config = database
    db = sqlite3.connect(path)
    db.executemany(
        "INSERT INTO ai_assignment (member, position, model_ref) VALUES ('chief', ?, ?)",
        [(0, "nvidia:ultra"), (1, "groq:gpt-oss"), (2, "cloudflare:gpt-oss")],
    )
    db.commit()
    db.close()
    command.upgrade(config, "0028")
    db = sqlite3.connect(path)
    assert db.execute("SELECT name, division FROM project WHERE key='personal'").fetchone() == (
        "Personal",
        "personal",
    )
    rows = db.execute(
        "SELECT model_ref FROM ai_assignment WHERE member='assistant' ORDER BY position"
    ).fetchall()
    assert [r[0] for r in rows] == ["nvidia:ultra", "groq:gpt-oss", "cloudflare:gpt-oss"]
    assert db.execute(
        "SELECT source FROM ai_assignment_history WHERE member='assistant'"
    ).fetchall() == [("seed",)]
    db.close()
    command.downgrade(config, "0027")
    db = sqlite3.connect(path)
    assert db.execute("SELECT COUNT(*) FROM ai_assignment WHERE member='assistant'").fetchone() == (
        0,
    )
    assert db.execute("SELECT division FROM project WHERE key='personal'").fetchone() == ("",)
    db.close()


def test_the_migration_keeps_what_the_owner_set(database: tuple[Path, Config]) -> None:
    path, config = database
    db = sqlite3.connect(path)
    db.execute(
        "INSERT INTO project (key, name, objective, status, summary, division) VALUES "
        "('personal', 'Home', 'mine', 'active', 'my words', '')"
    )
    db.execute("INSERT INTO ai_assignment (member, position, model_ref) VALUES ('chief', 0, 'a:b')")
    db.execute(
        "INSERT INTO ai_assignment (member, position, model_ref) VALUES ('assistant', 0, 'x:y')"
    )
    db.commit()
    db.close()
    command.upgrade(config, "0028")
    db = sqlite3.connect(path)
    assert db.execute(
        "SELECT name, objective, summary, division FROM project WHERE key='personal'"
    ).fetchone() == ("Home", "mine", "my words", "personal")
    assert db.execute(
        "SELECT model_ref FROM ai_assignment WHERE member='assistant'"
    ).fetchall() == [("x:y",)]
    db.close()


def test_a_fresh_install_gets_personal_but_no_list_until_the_first_start(
    database: tuple[Path, Config],
) -> None:
    path, config = database
    command.upgrade(config, "head")
    db = sqlite3.connect(path)
    assert db.execute("SELECT division FROM project WHERE key='personal'").fetchone() == (
        "personal",
    )
    assert db.execute("SELECT COUNT(*) FROM ai_assignment").fetchone() == (0,)
    db.close()

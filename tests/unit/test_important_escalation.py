"""Important approvals and jobs escalate: 3 reminders, then 3 calls 5 minutes apart, then stop.

On fakes only (no Telegram, no speech engine, no real call), with the real notifier, voice
courier and call desk from the voice-and-calls tests, and a clock the tests move.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config

from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.escalation_repository import SqliteEscalationRepository
from aos.adapters.system.settings import EscalationSettings
from aos.app.execution.catalogue import build_registry
from aos.app.notification.escalation import (
    APPROVAL,
    EXHAUSTED,
    JOB,
    Escalation,
    Item,
    Next,
    Rules,
    call_words,
    next_step,
)
from aos.app.notification.escalator import Escalator
from aos.app.notification.important_tool import IMPORTANT, MarkImportant, top_level
from aos.domain.events.entry import TYPES
from aos.domain.execution.approval import Request
from aos.domain.execution.permission import Level
from aos.domain.notification.spoken import spoken_words
from aos.domain.team.job import Job, JobStatus
from aos.entrypoints.service.escalation_wiring import important, rules_of
from aos.ports.caller import CallOutcome
from tests.unit.test_alarms import local
from tests.unit.test_telegram_voice_and_calls import NOON, FakeCaller, Rig

ROOT = Path(__file__).resolve().parents[2]
MISSED = CallOutcome.MISSED


# --- fakes ----------------------------------------------------------------------------------


class Store:
    """The escalation table, in memory."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], Escalation] = {}

    def get(self, item_kind: str, item_id: str) -> Escalation | None:
        return self.rows.get((item_kind, item_id))

    def save(self, escalation: Escalation) -> None:
        self.rows[(escalation.item_kind, escalation.item_id)] = escalation

    def active(self) -> list[Escalation]:
        return sorted((e for e in self.rows.values() if e.active), key=lambda e: e.started_at)

    def prune(self, before: datetime) -> int:
        return 0


class World:
    """What the items are right now: approvals waiting, jobs finished, decisions made."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], Item] = {}
        self.waiting: list[tuple[str, str, datetime]] = []

    def ask(self, item_id: str, at: datetime, title: str = "Kiara needs your approval: Push") -> None:
        self.items[(APPROVAL, item_id)] = Item(title=title, ready_at=at)
        self.waiting.append((APPROVAL, item_id, at))

    def decide(self, item_id: str, how: str = "approved") -> None:
        self.items[(APPROVAL, item_id)] = Item(closed=how)
        self.waiting = [w for w in self.waiting if w[1] != item_id]

    def look(self, kind: str, item_id: str) -> Item:
        return self.items.get((kind, item_id), Item(closed="gone"))


class Setup:
    def __init__(  # noqa: PLR0913 - each knob a test turns
        self,
        tmp: Path,
        caller: FakeCaller | None = None,
        *,
        at: datetime = NOON,
        store: Store | SqliteEscalationRepository | None = None,
        rules: Rules | None = None,
        with_desk: bool = True,
    ) -> None:
        self.rig = Rig(tmp, caller, at=at)
        self.caller = caller
        self.world = World()
        self.store = store or Store()
        if not with_desk:
            self.rig.notifier._calls = None  # no call desk at all
        self.escalator = Escalator(
            self.store,
            self.world.look,
            self.rig.notifier,
            self.rig.clock,
            rules,
            waiting=lambda: list(self.world.waiting),
            announce=self.rig.log,
        )

    def at(self, minutes: float) -> None:
        """Move the clock to `minutes` after NOON and tick."""
        self.rig.clock.at = NOON + timedelta(minutes=minutes)
        self.escalator.tick()

    @property
    def calls(self) -> int:
        return len(self.caller.calls) if self.caller else 0

    def outcomes(self) -> list[str]:
        return self.rig.log.outcomes("notify.escalation")


def run_minutes(setup: Setup, until: int) -> list[tuple[int, int, int, int]]:
    """(minute, texts, voice notes, calls) after each minute's tick, to read the timeline."""
    seen = []
    for minute in range(until + 1):
        setup.at(minute)
        seen.append((minute, len(setup.rig.wire.texts), len(setup.rig.wire.voices), setup.calls))
    return seen


def changes(timeline: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    out, last = [], (0, 0, 0)
    for minute, *counts in timeline:
        if tuple(counts) != last:
            out.append((minute, *counts))
            last = tuple(counts)
    return out


# --- the timeline ---------------------------------------------------------------------------


def test_an_unanswered_l2_approval_gets_two_reminders_and_three_calls_then_stops(
    tmp_path: Path,
) -> None:
    setup = Setup(tmp_path, FakeCaller(MISSED, MISSED, MISSED))
    setup.world.ask("ab12cd34", NOON)
    timeline = changes(run_minutes(setup, 60))
    # (minute, texts, voice notes, calls): reminder 2 at +5, the voice reminder at +10,
    # calls at +15, +20 and +25, and nothing after.
    assert timeline == [(5, 1, 0, 0), (10, 1, 1, 0), (15, 1, 1, 1), (20, 1, 1, 2), (25, 1, 1, 3)]
    [row] = setup.store.rows.values()
    assert row.stopped_reason == EXHAUSTED and row.step == 6
    assert "escalation exhausted" in setup.outcomes()
    assert "Kiara needs your approval: Push (id ab12cd34)" in setup.rig.wire.texts[0]


def test_the_voice_reminder_and_the_call_are_in_her_voice_and_do_not_read_the_id(
    tmp_path: Path,
) -> None:
    setup = Setup(tmp_path, FakeCaller(MISSED))
    setup.world.ask("ab12cd34", NOON, "Kiara needs your approval: Push your code in bazaar")
    run_minutes(setup, 15)
    voice_words, call_said = setup.rig.speech.said[0], setup.rig.speech.said[1]
    assert voice_words[1] == "assistant" and "ab12cd34" not in voice_words[0]
    assert call_said == ("Sir, Kiara needs your approval: Push your code in bazaar.", "assistant")


def test_approving_after_reminder_two_stops_everything(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller())
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 6)
    assert len(setup.rig.wire.texts) == 1
    setup.world.decide("ab12cd34", "approved")
    run_minutes(setup, 60)
    assert len(setup.rig.wire.texts) == 1 and setup.rig.wire.voices == [] and setup.calls == 0
    assert setup.store.rows[(APPROVAL, "ab12cd34")].stopped_reason == "approved"
    assert "stopped: approved" in setup.outcomes()


def test_a_stop_from_the_decision_hook_is_immediate(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller())
    setup.world.ask("ab12cd34", NOON)
    setup.at(0)
    assert setup.escalator.stop(APPROVAL, "ab12cd34", "declined")
    assert not setup.escalator.stop(APPROVAL, "ab12cd34", "declined")
    run_minutes(setup, 40)
    assert setup.rig.wire.texts == [] and setup.calls == 0


def test_answering_call_one_stops_the_calls_and_one_text_lists_what_waits(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller(CallOutcome.ANSWERED))
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 60)
    assert setup.calls == 1
    assert len(setup.rig.wire.texts) == 2  # reminder 2, then the one "still waiting" text
    assert "Still waiting on you" in setup.rig.wire.texts[-1]
    assert "ab12cd34" in setup.rig.wire.texts[-1]
    assert setup.store.rows[(APPROVAL, "ab12cd34")].stopped_reason == "answered"


def test_a_reply_to_a_reminder_stops_that_item(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller())
    setup.world.ask("ab12cd34", NOON)
    setup.world.ask("ee55ff66", NOON, "Ananya needs your approval: Publish")
    run_minutes(setup, 6)
    assert setup.escalator.replied("Still waiting on you\nDev ... (id ab12cd34)") == 1
    assert setup.escalator.replied("") == 0
    assert setup.store.rows[(APPROVAL, "ab12cd34")].stopped_reason == "replied"
    assert setup.store.rows[(APPROVAL, "ee55ff66")].active


def test_two_important_items_share_reminders_and_one_call_reads_both(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller(MISSED, MISSED, MISSED))
    setup.world.ask("ab12cd34", NOON, "Kiara needs your approval: Push")
    setup.world.ask("ee55ff66", NOON, "Ananya needs your approval: Publish")
    timeline = changes(run_minutes(setup, 60))
    assert timeline == [(5, 1, 0, 0), (10, 1, 1, 0), (15, 1, 1, 1), (20, 1, 1, 2), (25, 1, 1, 3)]
    assert "two things are waiting on you" in setup.rig.wire.texts[0]
    said = setup.rig.speech.said[1][0]
    assert said == "Sir, two things need you: Kiara needs your approval: Push. Ananya needs your " + (
        "approval: Publish."
    )


def test_a_later_item_joins_the_next_call_instead_of_its_own(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller(MISSED, MISSED, MISSED, MISSED))
    setup.world.ask("ab12cd34", NOON)
    setup.world.ask("ee55ff66", NOON + timedelta(minutes=2), "Ananya needs your approval: Pub")
    run_minutes(setup, 60)
    # the second item, in its call phase at +15, is on the first item's call: three calls in all
    assert setup.calls == 3
    assert len(setup.rig.wire.texts) == 2 and len(setup.rig.wire.voices) == 2
    for row in setup.store.rows.values():
        assert row.step == 6 and row.stopped_reason == EXHAUSTED


def test_a_call_reads_three_items_and_counts_the_rest() -> None:
    said = call_words(["A waits", "B waits", "C waits", "D waits"])
    assert said == "Sir, four things need you: A waits. B waits. C waits. And 1 more."


# --- the rules ------------------------------------------------------------------------------


def test_at_night_a_non_critical_item_waits_until_quiet_hours_end(tmp_path: Path) -> None:
    night = local(2026, 12, 6, 23, 30)
    setup = Setup(tmp_path, FakeCaller(), at=night)
    setup.world.ask("ab12cd34", night)
    for minute in range(0, 60, 5):
        setup.rig.clock.at = night + timedelta(minutes=minute)
        setup.escalator.tick()
    assert setup.rig.wire.texts == [] and setup.calls == 0
    setup.rig.clock.at = local(2026, 12, 7, 7, 1)
    setup.escalator.tick()
    assert len(setup.rig.wire.texts) == 1  # reminder 2, the first thing after quiet hours
    assert setup.store.rows[(APPROVAL, "ab12cd34")].step == 2


def test_at_night_a_critical_item_still_rings(tmp_path: Path) -> None:
    night = local(2026, 12, 6, 23, 30)
    setup = Setup(tmp_path, FakeCaller(MISSED, MISSED, MISSED), at=night)
    setup.world.items[(JOB, "j1")] = Item(title="Kiara could not finish: deploy", ready_at=night)
    setup.escalator.flag(JOB, "j1", critical=True)
    for minute in range(0, 40):
        setup.rig.clock.at = night + timedelta(minutes=minute)
        setup.escalator.tick()
    assert setup.calls == 3


def test_switched_off_it_pauses_and_carries_on_from_its_step(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller())
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 6)
    setup.rig.off = True
    for minute in range(7, 40):
        setup.at(minute)
    assert len(setup.rig.wire.texts) == 1 and setup.rig.wire.voices == [] and setup.calls == 0
    setup.rig.off = False
    setup.at(40)
    assert len(setup.rig.wire.voices) == 1  # reminder 3 next, not a jump to the calls
    assert setup.store.rows[(APPROVAL, "ab12cd34")].step == 3


def test_a_call_over_the_limits_becomes_a_voice_note_and_the_step_counts(tmp_path: Path) -> None:
    caller = FakeCaller(*[MISSED] * 10)
    setup = Setup(tmp_path, caller)
    for _ in range(6):  # the hour's six calls are spent already
        setup.rig.desk._budget.spend(NOON)
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 16)
    assert setup.calls == 0 and len(setup.rig.wire.voices) == 2  # reminder 3, then the call
    assert setup.store.rows[(APPROVAL, "ab12cd34")].step == 4
    assert "not placed" in setup.rig.log.outcomes("notify.call")


def test_without_a_caller_set_up_calls_become_voice_notes(tmp_path: Path) -> None:
    setup = Setup(tmp_path, None)
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 60)
    assert len(setup.rig.wire.voices) == 4  # the voice reminder, then each of the three calls
    assert setup.store.rows[(APPROVAL, "ab12cd34")].stopped_reason == EXHAUSTED
    reasons = [d["reason"] for k, d in setup.rig.log.events if k == "notify.call"]
    assert reasons == ["caller not set up"]  # said once


def test_with_no_call_desk_at_all_a_call_is_a_voice_note(tmp_path: Path) -> None:
    setup = Setup(tmp_path, None, with_desk=False)
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 16)
    assert len(setup.rig.wire.voices) == 2
    assert "call not placed: no call desk" in setup.outcomes()


def test_disabled_it_does_nothing(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller(), rules=Rules(enabled=False))
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 40)
    assert setup.rig.wire.texts == [] and setup.calls == 0 and setup.store.rows == {}


def test_an_l1_request_is_not_important_and_l2_and_l3_are() -> None:
    def asked(level: Level) -> Request:
        return Request("x", "t", level, "a", "b", "", NOON, "f")

    assert not important(asked(Level.SAFE))
    assert important(asked(Level.APPROVAL)) and important(asked(Level.HIGH_RISK))


def test_a_flagged_job_waits_for_the_work_then_its_report_is_reminder_one(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller())
    setup.world.items[(JOB, "j1")] = Item(title="Kiara is working on: fix")  # not finished
    setup.escalator.flag(JOB, "j1")
    run_minutes(setup, 20)
    assert setup.rig.wire.texts == [] and setup.store.rows[(JOB, "j1")].step == 0
    finished = NOON + timedelta(minutes=20)
    setup.world.items[(JOB, "j1")] = Item(title="Kiara finished: fix", ready_at=finished)
    setup.at(21)
    assert setup.store.rows[(JOB, "j1")].step == 1
    setup.at(25)
    assert "Kiara finished: fix (job j1)" in setup.rig.wire.texts[0]


def test_a_cancelled_flagged_job_stops(tmp_path: Path) -> None:
    setup = Setup(tmp_path, FakeCaller())
    setup.world.items[(JOB, "j1")] = Item(closed="cancelled")
    setup.escalator.flag(JOB, "j1")
    setup.at(1)
    assert setup.store.rows[(JOB, "j1")].stopped_reason == "cancelled"
    with pytest.raises(ValueError, match="flagged important"):
        setup.escalator.flag("task", "t1")


def test_the_step_logic_with_one_reminder_goes_straight_to_calls() -> None:
    rules = Rules(reminders=1, calls=2)
    first = Escalation(APPROVAL, "a", NOON).begun(NOON, rules)
    assert next_step(first, rules) is Next.CALL and first.next_at == NOON + timedelta(minutes=5)
    second = first.advanced(NOON + timedelta(minutes=5), rules)
    assert second.next_at == NOON + timedelta(minutes=10)
    assert second.advanced(NOON + timedelta(minutes=10), rules).stopped_reason == EXHAUSTED


# --- restart: the state is stored -------------------------------------------------------------


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, Config]]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0029")
    yield database, config


def test_migration_0030_adds_the_escalation_table_and_removes_it(
    database: tuple[Path, Config],
) -> None:
    path, config = database
    command.upgrade(config, "0030")
    db = sqlite3.connect(path)
    columns = [row[1] for row in db.execute("PRAGMA table_info(escalation)")]
    assert columns == [
        "item_kind",
        "item_id",
        "step",
        "next_at",
        "started_at",
        "stopped_reason",
        "critical",
    ]
    db.close()
    command.downgrade(config, "0029")
    db = sqlite3.connect(path)
    assert db.execute("SELECT name FROM sqlite_master WHERE name='escalation'").fetchone() is None
    db.close()


def test_a_restart_mid_escalation_carries_on_from_the_stored_step(
    tmp_path: Path, database: tuple[Path, Config]
) -> None:
    path, config = database
    command.upgrade(config, "head")
    repo = SqliteEscalationRepository(session_factory(create_sqlite_engine(path)))
    first = Setup(tmp_path, FakeCaller(MISSED), store=repo)
    first.world.ask("ab12cd34", NOON)
    run_minutes(first, 16)  # reminder 2, reminder 3, call 1
    assert first.calls == 1

    again = SqliteEscalationRepository(session_factory(create_sqlite_engine(path)))
    second = Setup(tmp_path, FakeCaller(MISSED, MISSED), store=again)  # a new process
    second.world = first.world
    second.escalator._look = first.world.look
    second.escalator._waiting = lambda: list(first.world.waiting)
    for minute in range(17, 60):
        second.at(minute)
    assert second.calls == 2 and second.rig.wire.texts == [] and second.rig.wire.voices == []
    stored = again.get(APPROVAL, "ab12cd34")
    assert stored is not None and stored.stopped_reason == EXHAUSTED
    assert stored.started_at.tzinfo is not None
    assert again.prune(datetime(2100, 1, 1, tzinfo=UTC)) == 1


# --- flags, settings, the log ---------------------------------------------------------------


def test_an_employee_flags_the_job_he_asked_for() -> None:
    def job(job_id: str, parent: str = "") -> Job:
        return Job(job_id, "engineer", "t", "b", NOON, JobStatus.IN_PROGRESS, parent=parent)

    jobs = {"root": job("root"), "mid": job("mid", "root"), "leaf": job("leaf", "mid")}
    flagged: list[tuple[str, str]] = []

    def flag(kind: str, item_id: str) -> Escalation:
        flagged.append((kind, item_id))
        return Escalation(kind, item_id, NOON)

    tool = MarkImportant(SimpleNamespace(job=jobs.get), flag, lambda: "leaf")  # type: ignore[arg-type]
    result = tool.invoke({})
    assert result.ok and flagged == [(JOB, "root")]
    assert top_level(jobs.get, "nope") is None
    assert not MarkImportant(SimpleNamespace(job=jobs.get), flag, lambda: "").invoke({}).ok  # type: ignore[arg-type]
    assert build_registry().get(IMPORTANT).level is Level.SAFE


def test_settings_default_to_the_owners_rule() -> None:
    rules = rules_of(EscalationSettings())
    assert (rules.enabled, rules.reminders, rules.calls) == (True, 3, 3)
    assert rules.reminder_gap == rules.call_gap == timedelta(minutes=5)
    with pytest.raises(ValueError, match="less than or equal to 3"):
        EscalationSettings(calls=4)


def test_every_step_is_logged_and_the_log_knows_the_event(tmp_path: Path) -> None:
    assert "notify.escalation" in TYPES
    setup = Setup(tmp_path, FakeCaller(MISSED))
    setup.world.ask("ab12cd34", NOON)
    run_minutes(setup, 15)
    events = [d for k, d in setup.rig.log.events if k == "notify.escalation"]
    assert [d["outcome"] for d in events] == [
        "started (reminder 1 is the item itself)",
        "reminder sent",
        "voice reminder sent",
        "calling",
        "call missed",
    ]
    assert all(d["item"] == "approval:ab12cd34" for d in events)


def test_ids_are_never_spoken() -> None:
    assert spoken_words("Waiting", "Push (id ab12cd34)", "assistant") == (
        "Sir, a reminder: Waiting. Push."
    )

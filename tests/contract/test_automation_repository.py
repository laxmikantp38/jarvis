"""The automation tables, on real SQLite migrated by alembic."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite import automation_repository
from aos.adapters.persistence.sqlite.automation_repository import SqliteAutomationRepository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.app.scheduling.routine import default_automations
from aos.domain.scheduling.automation import Automation, Fire, Notify, Outcome, Run
from aos.domain.scheduling.recurrence import Recurrence

ROOT = Path(__file__).resolve().parents[2]
Sessions = sessionmaker[Session]
NOW = datetime(2026, 12, 7, 4, 30, tzinfo=UTC)


@pytest.fixture
def sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Sessions]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    yield session_factory(create_sqlite_engine(database))


def _weekly() -> Automation:
    return Automation(
        id="auto-1",
        name="Week plan",
        member="manager",
        workspace="ghumr",
        instructions="Plan the week's posts.",
        recurrence=Recurrence(at=time(10, 0), days=frozenset({0, 3})),
        notify=Notify.FAILURE,
        catch_up=True,
        next_due_at=NOW,
        created_at=NOW,
    )


def test_an_automation_round_trips_and_its_runs_go_with_it(sessions: Sessions) -> None:
    repo = SqliteAutomationRepository(sessions)
    repo.save(_weekly())
    assert repo.get("auto-1") == _weekly()  # instants come back as UTC, not naive
    first = repo.add_run(Run("auto-1", NOW, Outcome.RUNNING, Fire.SCHEDULE, NOW, job_id="j1"))
    repo.add_run(Run("auto-1", NOW, Outcome.SKIPPED_OFF, finished_at=NOW))
    assert [r.outcome for r in repo.open_runs()] == [Outcome.RUNNING]
    repo.save_run(first.ended(Outcome.COMPLETED, NOW + timedelta(minutes=5)))
    newest, oldest = repo.runs("auto-1")
    assert (newest.outcome, oldest.outcome, oldest.job_id) == (
        Outcome.SKIPPED_OFF,
        Outcome.COMPLETED,
        "j1",
    )
    assert repo.latest_runs()["auto-1"].id == newest.id
    assert repo.open_runs() == []
    assert repo.delete("auto-1") is True
    assert (repo.get("auto-1"), repo.runs("auto-1"), repo.delete("auto-1")) == (None, [], False)


def test_seeding_never_overwrites_an_edited_one(sessions: Sessions) -> None:
    repo = SqliteAutomationRepository(sessions)
    assert repo.add_missing(default_automations()) == ["daily-summary", "weekly-report"]
    daily = repo.get("daily-summary")
    assert daily is not None and not daily.enabled
    repo.save(replace(daily, enabled=True, name="My evening summary"))
    assert repo.add_missing(default_automations()) == []
    kept = repo.get("daily-summary")
    assert kept is not None and (kept.enabled, kept.name) == (True, "My evening summary")


def test_old_runs_are_dropped_beyond_the_kept_number(
    sessions: Sessions, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(automation_repository, "RUNS_KEPT", 3)
    repo = SqliteAutomationRepository(sessions)
    repo.save(_weekly())
    for minute in range(5):
        repo.add_run(Run("auto-1", NOW + timedelta(minutes=minute), Outcome.SKIPPED_OFF))
    kept = repo.runs("auto-1")
    assert [r.fired_at.minute for r in kept] == [34, 33, 32]

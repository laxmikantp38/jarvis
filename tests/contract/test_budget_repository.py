"""The budget table and the month's spend, on real SQLite migrated by alembic."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.budget_repository import SqliteBudgetRepository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.models import TeamJobRow
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.domain.ai.budget import SpendRow, new_budget
from aos.domain.ai.usage import Attempt, Outcome

ROOT = Path(__file__).resolve().parents[2]
Sessions = sessionmaker[Session]
MONTH = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Sessions]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    yield session_factory(create_sqlite_engine(database))


def test_a_budget_is_saved_changed_marked_and_removed(sessions: Sessions) -> None:
    repo = SqliteBudgetRepository(sessions)
    first = repo.save(new_budget("provider", "openai", "10"))
    again = repo.save(new_budget("provider", "openai", "20", "90"))
    assert again.id == first.id
    repo.mark_alerted(first.id, "2026-12", "alert")
    (held,) = repo.all()
    assert (held.limit_usd, held.alert_pct, held.level_sent("2026-12")) == (20, 90, "alert")
    assert held.level_sent("2027-01") == ""
    assert repo.delete(first.id) is True
    assert repo.delete(first.id) is False
    assert repo.all() == []


def _attempt(at: datetime, member: str, job: str, cost: float) -> Attempt:
    return Attempt(
        at=at,
        member=member,
        job_id=job,
        provider_id="openai",
        model_id="gpt-x",
        outcome=Outcome.OK,
        cost_usd=cost,
        priced=True,
    )


def test_the_month_spend_groups_the_ledger_with_each_jobs_workspace(sessions: Sessions) -> None:
    with sessions() as session, session.begin():
        session.add(
            TeamJobRow(
                id="j1", member="engineer", status="done", project="ghumr", created_at=MONTH, doc={}
            )
        )
    ledger = SqliteUsageRepository(sessions)
    ledger.record(_attempt(datetime(2026, 11, 30, tzinfo=UTC), "engineer", "j1", 9.0))
    ledger.record(_attempt(datetime(2026, 12, 2, tzinfo=UTC), "engineer", "j1", 1.5))
    ledger.record(_attempt(datetime(2026, 12, 3, tzinfo=UTC), "engineer", "j1", 0.5))
    ledger.record(_attempt(datetime(2026, 12, 3, tzinfo=UTC), "eval:engineer", "", 2.0))
    ledger.record(_attempt(datetime(2026, 12, 3, tzinfo=UTC), "engineer", "", 0.0))

    rows = sorted(SqliteBudgetRepository(sessions).spend_since(MONTH), key=lambda r: r.member)

    assert rows == [
        SpendRow("openai", "gpt-x", "engineer", "ghumr", 2.0),
        SpendRow("openai", "gpt-x", "eval:engineer", "", 2.0),
    ]

"""Who is switched on or off, on real SQLite migrated by alembic."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.member_state_repository import SqliteMemberStateRepository
from aos.domain.team.workforce import MemberState

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    yield session_factory(create_sqlite_engine(database))


def test_a_switch_is_saved_replaced_and_read_back(sessions: sessionmaker[Session]) -> None:
    repo = SqliteMemberStateRepository(sessions)
    at = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
    assert repo.all() == []
    repo.save(MemberState("producer", enabled=False, reason="on leave", changed_at=at))
    (held,) = repo.all()
    assert (held.member, held.enabled, held.reason, held.changed_at) == (
        "producer",
        False,
        "on leave",
        at,
    )
    repo.save(MemberState("producer", enabled=True, changed_at=at))
    (back,) = repo.all()
    assert back.enabled is True
    assert back.reason == ""

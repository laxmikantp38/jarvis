"""Post numbers on real SQLite migrated by alembic: an unavailable metric stays null, never 0."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.social_insight_repository import (
    SqliteSocialInsightRepository,
)
from aos.domain.marketing.insight import FIRST, SocialInsight

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    yield session_factory(create_sqlite_engine(database))


def test_a_reading_keeps_its_nulls_and_reason(sessions: sessionmaker[Session]) -> None:
    repo = SqliteSocialInsightRepository(sessions)
    at = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    assert repo.for_publications(["p1"]) == []
    repo.add(SocialInsight("p1", FIRST, at, {"likes": 0, "reach": None}, "token lacks x"))
    (back,) = repo.for_publications(["p1", "p2"])
    assert back.metrics == {"likes": 0, "reach": None}
    assert back.available == {"likes": 0}
    assert (back.stage, back.reason, back.fetched_at) == (FIRST, "token lacks x", at)

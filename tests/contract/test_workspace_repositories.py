"""Workspace division and the social account registry against a real migrated database."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.work_repository import (
    SqliteProjectRepository,
    SqliteSocialAccountRepository,
)
from aos.app.work.projects import SUPERSEDED, default_projects
from aos.domain.work.project import Division, Project
from aos.domain.work.social import SocialAccount, default_accounts

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    path = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(path))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    yield path


def sessions_of(path: Path) -> sessionmaker[Session]:
    return session_factory(create_sqlite_engine(path))


class TestDivision:
    def test_seeding_backfills_the_division_of_existing_rows_without_touching_edits(
        self, database: Path
    ) -> None:
        db = sqlite3.connect(database)
        db.execute(
            "INSERT INTO project (key,name,objective,status) VALUES "
            "('ghumr','GHUMR','my own words','active'),('railzy','Railzy','x','active')"
        )
        db.commit()
        db.close()
        projects = SqliteProjectRepository(sessions_of(database))
        projects.add_missing(default_projects(), SUPERSEDED)
        found = {p.key: p for p in projects.all()}
        assert found["ghumr"].division is Division.BUSINESS
        assert found["ghumr"].objective == "my own words"
        assert found["railzy"].site == "https://railzy.in"
        assert found["etu"].division is Division.PERSONAL
        assert not found["freelance"].is_workspace

    def test_an_unknown_stored_division_reads_as_none(self, database: Path) -> None:
        db = sqlite3.connect(database)
        db.execute(
            "INSERT INTO project (key,name,objective,status,division) VALUES "
            "('odd','Odd','x','active','sideways')"
        )
        db.commit()
        db.close()
        odd = SqliteProjectRepository(sessions_of(database)).get("odd")
        assert odd is not None and odd.division is None and not odd.is_workspace

    def test_the_old_key_resolves(self, database: Path) -> None:
        projects = SqliteProjectRepository(sessions_of(database))
        projects.add_missing([Project("etu", "ETU", "o", division=Division.PERSONAL)])
        found = projects.get("content")
        assert found is not None and found.key == "etu"


class TestSocialAccounts:
    def repos(self, database: Path):  # type: ignore[no-untyped-def]
        sessions = sessions_of(database)
        projects = SqliteProjectRepository(sessions)
        projects.add_missing(default_projects(), SUPERSEDED)
        return SqliteSocialAccountRepository(sessions)

    def test_seed_is_idempotent_and_starts_unconnected(self, database: Path) -> None:
        accounts = self.repos(database)
        assert accounts.add_missing(default_accounts()) == 6
        assert accounts.add_missing(default_accounts()) == 0
        found = accounts.all()
        assert len(found) == 6 and not any(a.connected for a in found)
        assert {a.workspace for a in found} == {"ghumr", "etu"}

    def test_an_account_for_an_unknown_workspace_is_skipped(self, database: Path) -> None:
        accounts = self.repos(database)
        ghost = SocialAccount("nowhere", "youtube", "@x", "https://x")
        assert accounts.add_missing([ghost]) == 0
        assert accounts.all() == []

    def test_lookup_by_project_alias_and_connected_flag(self, database: Path) -> None:
        accounts = self.repos(database)
        accounts.add_missing(default_accounts())
        assert accounts.get("content", "youtube") is not None
        assert accounts.get("content", "youtube").handle == "@ExploreTheUnmapped"  # type: ignore[union-attr]
        assert len(accounts.for_project("etu")) == 3
        accounts.set_connected("etu", "instagram", connected=True)
        assert accounts.get("etu", "instagram").connected  # type: ignore[union-attr]
        assert not accounts.get("ghumr", "instagram").connected  # type: ignore[union-attr]
        accounts.set_connected("etu", "instagram", connected=False)
        assert not accounts.get("etu", "instagram").connected  # type: ignore[union-attr]
        accounts.set_connected("etu", "nope", connected=True)  # unknown row: nothing happens

    def test_a_credential_name_is_kept_but_never_a_token(self, database: Path) -> None:
        accounts = self.repos(database)
        accounts.add_missing(default_accounts())
        keys = {(a.workspace, a.platform): a.credential for a in accounts.all()}
        assert keys[("etu", "youtube")] == "youtube_refresh_token_etu"
        assert keys[("ghumr", "facebook")] == "meta_token_ghumr"

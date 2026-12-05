"""Project memory found by relevance: SQLite FTS5, migrated by the real migrations."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from aos.adapters.persistence.sqlite import work_repository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.work_repository import (
    SqliteProjectMemoryRepository,
    SqliteProjectRepository,
)
from aos.app.team import memory_tools
from aos.app.work.project_memory import ProjectMemory
from aos.app.work.projects import default_projects
from aos.domain.work.memory import MemoryKind

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
KALAM = "Kalamkriti Anarkali reel was re-voiced in Hinglish for Instagram"


@pytest.fixture
def memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ProjectMemory]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    sessions = session_factory(create_sqlite_engine(database))
    projects = SqliteProjectRepository(sessions)
    projects.add_missing(default_projects())
    yield ProjectMemory(projects, SqliteProjectMemoryRepository(sessions), lambda: NOW)
    work_repository._FTS_WARNED.clear()


def seed(memory: ProjectMemory) -> None:
    memory.remember("ghumr", "Free shipping above 999 rupees")
    memory.remember("ghumr", KALAM)
    memory.remember("ghumr", "Terracotta jewellery drop is planned for Diwali")
    memory.remember("railzy", "PNR status comes from the partner API")


class TestRecall:
    def test_loose_words_rank_the_best_entry_first(self, memory: ProjectMemory) -> None:
        seed(memory)
        found = memory.recall("ghumr", "anarkali reel hinglish")
        assert found[0].text == KALAM

    def test_prefix_matching(self, memory: ProjectMemory) -> None:
        seed(memory)
        assert [e.text for e in memory.recall("ghumr", "voic")] == [KALAM]
        assert [e.text for e in memory.recall("ghumr", "HINGLISH")] == [KALAM]

    def test_no_query_is_pinned_then_newest(self, memory: ProjectMemory) -> None:
        seed(memory)
        first = memory.recall("ghumr")[-1]
        memory.pin("ghumr", first.id, pinned=True)
        found = memory.recall("ghumr", "")
        assert found[0].id == first.id
        assert found[1].text.startswith("Terracotta")

    def test_hostile_query_never_raises(self, memory: ProjectMemory) -> None:
        seed(memory)
        assert memory.recall("ghumr", '"foo" OR NEAR(') == []
        assert memory.recall("ghumr", '"""') != []  # no words: the plain listing
        assert memory.recall("ghumr", "NOT * AND ( ) shipping")[0].text.startswith("Free")

    def test_empty_workspace(self, memory: ProjectMemory) -> None:
        seed(memory)
        assert memory.recall("freelance", "anything") == []

    def test_index_follows_delete(self, memory: ProjectMemory) -> None:
        seed(memory)
        entry = memory.recall("ghumr", "terracotta")[0]
        memory.remove("ghumr", entry.id)
        assert memory.recall("ghumr", "terracotta") == []

    def test_new_kinds_and_unknown_kind(self, memory: ProjectMemory) -> None:
        assert memory.remember("ghumr", "it worked", "worked").kind is MemoryKind.WORKED
        with pytest.raises(ValueError, match="kind must be one of"):
            memory.remember("ghumr", "x", "bogus")

    def test_newer_equal_match_wins(self, memory: ProjectMemory) -> None:
        sessions_row = memory._entries
        sessions_row.add(
            "ghumr", MemoryKind.NOTE, "poster style bold", "qa", NOW - timedelta(days=30)
        )
        sessions_row.add(
            "ghumr", MemoryKind.NOTE, "poster style calm", "qa", NOW - timedelta(days=1)
        )
        assert memory.recall("ghumr", "poster")[0].text == "poster style calm"

    def test_fts_missing_falls_back_to_the_word_filter(self, memory: ProjectMemory) -> None:
        seed(memory)
        sessions = memory._entries._sessions  # type: ignore[attr-defined]
        with sessions() as session, session.begin():
            for trigger in ("ai", "ad", "au"):
                session.execute(text(f"DROP TRIGGER project_memory_fts_{trigger}"))
            session.execute(text("DROP TABLE project_memory_fts"))
        found = memory.recall("ghumr", "anarkali hinglish")
        assert [e.text for e in found] == [KALAM]
        assert memory.recall("ghumr", "anarkali nothing") == []


class TestBrief:
    def test_relevant_entries_come_before_the_newest(self, memory: ProjectMemory) -> None:
        memory.remember("ghumr", "Terracotta jewellery drop is planned for Diwali")
        for n in range(14):
            memory.remember("ghumr", f"filler note {n}")
        brief = memory.context_for("ghumr", "write a post on terracotta jewellery")
        assert "Terracotta jewellery" in brief
        assert "filler note 13" in brief
        assert memory.context_for("ghumr").count("Terracotta") == 0

    def test_no_duplicates(self, memory: ProjectMemory) -> None:
        memory.remember("ghumr", "Terracotta jewellery drop")
        assert memory.context_for("ghumr", "terracotta").count("Terracotta jewellery drop") == 1


class TestTool:
    def tool(  # type: ignore[no-untyped-def]
        self, memory: ProjectMemory, project: str, member: str, works: bool = True
    ):
        return memory_tools.Recall(
            memory, lambda: (project, member), lambda m, p: works or p != "railzy"
        )

    def test_a_project_job_cannot_read_another_project(self, memory: ProjectMemory) -> None:
        seed(memory)
        result = self.tool(memory, "ghumr", "manager").invoke({"project": "railzy"})
        assert not result.ok

    def test_a_job_without_project_searches_every_workspace(self, memory: ProjectMemory) -> None:
        seed(memory)
        result = self.tool(memory, "", "chief").invoke({"project": "", "query": "api shipping"})
        lines = result.outputs["entries"].splitlines()
        assert len(lines) == 2
        assert any("workspace ghumr" in line for line in lines)
        assert any("workspace railzy" in line for line in lines)
        assert all(line.startswith("#") for line in lines)

    def test_cross_search_skips_workspaces_the_member_may_not_work_in(
        self, memory: ProjectMemory
    ) -> None:
        seed(memory)
        result = self.tool(memory, "", "chief", works=False).invoke({"query": "api shipping"})
        assert "railzy" not in result.outputs["entries"]
        assert "workspace ghumr" in result.outputs["entries"]

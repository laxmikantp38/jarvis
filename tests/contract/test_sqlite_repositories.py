"""Adapters against a real database, built by the real migrations.

The spine says an adapter is compliant only when it satisfies its port
identically, so nothing here is faked: this is SQLite, migrated by alembic.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.ai_repository import SqliteAiRepository
from aos.adapters.persistence.sqlite.content_repository import SqliteFootageRepository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.event_repository import SqliteEventRepository
from aos.adapters.persistence.sqlite.execution_repository import SqliteApprovalRepository
from aos.adapters.persistence.sqlite.models import AiProviderRow, ProjectRow, TeamJobRow
from aos.adapters.persistence.sqlite.studio_repository import SqliteJobRepository
from aos.adapters.persistence.sqlite.trigger_repository import SqliteTriggerRepository
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.adapters.persistence.sqlite.work_repository import (
    SqliteEventStore,
    SqliteProjectMemoryRepository,
    SqliteProjectRepository,
    SqliteTaskRepository,
    SqliteUserFactRepository,
)
from aos.domain.ai.registry import Capability, Kind, ModelEntry, Override, Provider
from aos.domain.ai.usage import Attempt, Outcome, Totals
from aos.domain.content.footage import FootageReserve
from aos.domain.execution.approval import Channel, Request
from aos.domain.execution.approval import Outcome as ApprovalOutcome
from aos.domain.execution.permission import Level
from aos.domain.memory.classification import Confidentiality
from aos.domain.scheduling.recurrence import WEEKDAYS, Recurrence
from aos.domain.scheduling.trigger import NotificationClass, Trigger
from aos.domain.team.job import Job, JobStatus, Priority
from aos.domain.work.event import Event, EventType
from aos.domain.work.memory import MemoryKind
from aos.domain.work.project import Project, ProjectStatus
from aos.domain.work.task import Task

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 9, 19, 10, 0, tzinfo=UTC)

Sessions = sessionmaker[Session]


@pytest.fixture
def sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Sessions]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")

    yield session_factory(create_sqlite_engine(database))


class TestTriggers:
    def test_a_trigger_survives_a_restart(self, sessions: Sessions) -> None:
        """Schedule state is read from disk, not reconstructed from code."""
        original = Trigger(
            key="wake",
            title="Morning",
            body="Time to get up.",
            recurrence=Recurrence(at=time(6, 0), days=WEEKDAYS),
            notification_class=NotificationClass.CRITICAL,
            next_due_at=datetime(2026, 9, 20, 0, 30, tzinfo=UTC),
        )
        SqliteTriggerRepository(sessions).save(original)

        reloaded = SqliteTriggerRepository(sessions).get("wake")

        assert reloaded == original

    def test_timestamps_come_back_as_utc_not_naive(self, sessions: Sessions) -> None:
        """SQLite has no timezone-aware column; the adapter must attach it."""
        repository = SqliteTriggerRepository(sessions)
        repository.save(
            Trigger(
                key="gym",
                title="Gym",
                body="",
                recurrence=Recurrence(at=time(7, 30)),
                next_due_at=datetime(2026, 9, 20, 2, 0, tzinfo=UTC),
            )
        )
        reloaded = repository.get("gym")

        assert reloaded is not None
        assert reloaded.next_due_at is not None
        assert reloaded.next_due_at.tzinfo is not None

    def test_seeding_never_overwrites_an_edited_trigger(self, sessions: Sessions) -> None:
        repository = SqliteTriggerRepository(sessions)
        repository.save(
            Trigger(
                key="wake",
                title="My own wording",
                body="",
                recurrence=Recurrence(at=time(5, 30)),
                enabled=False,
            )
        )

        inserted = repository.add_missing(
            [
                Trigger(key="wake", title="Morning", body="", recurrence=Recurrence(at=time(6, 0))),
                Trigger(key="gym", title="Gym", body="", recurrence=Recurrence(at=time(7, 30))),
            ]
        )

        assert inserted == ["gym"]
        kept = repository.get("wake")
        assert kept is not None
        assert kept.title == "My own wording"
        assert kept.enabled is False


class TestWork:
    def test_a_task_round_trips_with_its_classification(self, sessions: Sessions) -> None:
        SqliteProjectRepository(sessions).add_missing(
            [Project(key="freelance", name="Freelance", objective="")]
        )
        task = Task(
            id=str(uuid.uuid4()),
            project_key="freelance",
            title="Prepare the standup notes",
            created_at=NOW,
            confidentiality=Confidentiality.CLIENT,
        )
        repository = SqliteTaskRepository(sessions)
        repository.save(task)

        reloaded = repository.get(task.id)

        assert reloaded is not None
        assert reloaded.confidentiality is Confidentiality.CLIENT

    def test_completing_a_task_removes_it_from_the_open_list(self, sessions: Sessions) -> None:
        SqliteProjectRepository(sessions).add_missing(
            [Project(key="railzy", name="Railzy", objective="")]
        )
        repository = SqliteTaskRepository(sessions)
        task = Task(id="t1", project_key="railzy", title="Fix signup", created_at=NOW)
        repository.save(task)
        assert len(repository.open_tasks()) == 1

        repository.save(task.completed(NOW))

        assert repository.open_tasks() == []

    def test_a_project_that_does_not_exist_yet_says_so(self, sessions: Sessions) -> None:
        repository = SqliteProjectRepository(sessions)
        repository.add_missing(
            [
                Project(
                    key="naxova",
                    name="Naxova",
                    objective="Form the company.",
                    status=ProjectStatus.NOT_YET_FORMED,
                )
            ]
        )
        naxova = repository.get("naxova")

        assert naxova is not None
        assert naxova.exists_yet is False
        assert "not formed yet" in naxova.describe()


class TestAppendOnly:
    """AD-8: enforced at the storage layer, not by application discipline."""

    def _an_event(self) -> Event:
        return Event(
            id="e1",
            type=EventType.TASK_CREATED,
            occurred_at=NOW,
            recorded_at=NOW,
            payload={"title": "Fix signup"},
        )

    def test_events_can_be_appended_and_read_back(self, sessions: Sessions) -> None:
        store = SqliteEventStore(sessions)
        store.append(self._an_event())

        recent = store.recent()

        assert len(recent) == 1
        assert recent[0].type is EventType.TASK_CREATED

    def test_the_database_itself_refuses_an_update(self, sessions: Sessions) -> None:
        SqliteEventStore(sessions).append(self._an_event())

        with pytest.raises(DatabaseError, match="append-only"), sessions() as session:
            session.execute(text("update event set type = :t"), {"t": "tampered"})
            session.commit()

    def test_the_database_itself_refuses_a_delete(self, sessions: Sessions) -> None:
        SqliteEventStore(sessions).append(self._an_event())

        with pytest.raises(DatabaseError, match="append-only"), sessions() as session:
            session.execute(text("delete from event"))
            session.commit()


class TestFootageAndFacts:
    def test_the_reserve_starts_empty_rather_than_absent(self, sessions: Sessions) -> None:
        assert SqliteFootageRepository(sessions).get().clips_available == 0

    def test_the_reserve_round_trips(self, sessions: Sessions) -> None:
        repository = SqliteFootageRepository(sessions)
        repository.save(FootageReserve(clips_available=4, clips_per_publish=2))

        reloaded = repository.get()

        assert reloaded.clips_available == 4
        assert reloaded.days_covered == 2

    def test_a_user_fact_keeps_its_classification(self, sessions: Sessions) -> None:
        repository = SqliteUserFactRepository(sessions)
        repository.set("client.name", "Acme", Confidentiality.CLIENT)

        stored = repository.get("client.name")

        assert stored == ("Acme", Confidentiality.CLIENT)


class TestAiRegistry:
    @staticmethod
    def seeded(sessions: Sessions) -> SqliteAiRepository:
        repo = SqliteAiRepository(sessions)
        repo.save_provider(Provider("p", "P", Kind.OPENAI_COMPATIBLE, "p_api_key", "https://p/v1"))
        repo.save_provider(Provider("q", "Q", Kind.ANTHROPIC, "q_key"))
        chat = (Capability.CHAT, Capability.VISION)
        repo.save_model(ModelEntry("p", "a", "A", chat, 1.5, 3.0))
        repo.save_model(ModelEntry("p", "b", "B", (Capability.CHAT,)))
        repo.save_model(ModelEntry("q", "v", "V", (Capability.VIDEO,)))
        return repo

    def test_a_provider_of_a_removed_kind_is_skipped_and_can_be_deleted(
        self, sessions: Sessions
    ) -> None:
        repo = self.seeded(sessions)
        with sessions() as session, session.begin():
            session.add(
                AiProviderRow(
                    id="fal",
                    name="fal",
                    kind="fal",
                    base_url="",
                    secret_name="fal_key",  # noqa: S106
                    enabled=True,
                )
            )
        repo.save_model(ModelEntry("fal", "kling", "K", (Capability.VIDEO,)))
        assert [p.id for p in repo.providers()] == ["p", "q"]
        repo.delete_provider("fal")
        assert "fal:kling" not in {m.ref for m in repo.models()}
        with sessions() as session:
            assert session.get(AiProviderRow, "fal") is None

    def test_assignment_order_round_trips(self, sessions: Sessions) -> None:
        repo = self.seeded(sessions)
        repo.set_assignments("qa", ["p:b", "p:a"])
        assert repo.assignments() == {"qa": ["p:b", "p:a"]}
        repo.set_assignments("qa", ["p:a"])
        assert repo.assignments() == {"qa": ["p:a"]}

    def test_capabilities_and_prices_round_trip(self, sessions: Sessions) -> None:
        found = {m.model_id: m for m in self.seeded(sessions).models()}
        assert found["a"].capabilities == (Capability.CHAT, Capability.VISION)
        assert (found["a"].price_in, found["a"].price_out) == (1.5, 3.0)
        assert found["b"].price_in is None

    def test_deleting_a_model_leaves_no_dangling_assignment(self, sessions: Sessions) -> None:
        repo = self.seeded(sessions)
        repo.set_assignments("qa", ["p:a", "p:b"])
        repo.delete_model("p:a")
        assert repo.assignments() == {"qa": ["p:b"]}

    def test_deleting_a_provider_takes_its_models_and_assignments(self, sessions: Sessions) -> None:
        repo = self.seeded(sessions)
        repo.set_assignments("qa", ["p:a"])
        repo.delete_provider("p")
        assert [p.id for p in repo.providers()] == ["q"]
        assert [m.ref for m in repo.models()] == ["q:v"]
        assert repo.assignments() == {}


class TestModelUsage:
    @staticmethod
    def row(at: datetime, **over: object) -> Attempt:
        base = {
            "at": at,
            "member": "qa",
            "job_id": "j1",
            "provider_id": "nvidia",
            "model_id": "m1",
            "outcome": Outcome.OK,
            "input_tokens": 100,
            "output_tokens": 20,
            "cost_usd": 0.5,
            "priced": True,
        }
        return Attempt(**{**base, **over})  # type: ignore[arg-type]

    def test_a_row_round_trips(self, sessions: Sessions) -> None:
        repo = SqliteUsageRepository(sessions)
        repo.record(self.row(NOW, error="boom", latency_ms=1234, fallback_from="m0"))
        (found,) = repo.recent(5)
        assert found == self.row(NOW, error="boom", latency_ms=1234, fallback_from="m0")

    def test_today_totals_and_groups_ignore_older_rows(self, sessions: Sessions) -> None:
        repo = SqliteUsageRepository(sessions)
        repo.record(self.row(NOW))
        repo.record(self.row(NOW, member="chief", model_id="m2", cost_usd=1.0))
        repo.record(self.row(NOW - timedelta(days=2)))
        since = NOW - timedelta(hours=1)
        assert repo.totals(since) == Totals(2, 240, 1.5)
        by_member = {line.key: line for line in repo.today_by_member(since)}
        assert by_member["qa"].calls == 1
        assert by_member["chief"].cost_usd == 1.0
        assert {line.key for line in repo.today_by_model(since)} == {"nvidia:m1", "nvidia:m2"}

    def test_health_tracks_last_outcome_last_success_and_recent_failures(
        self, sessions: Sessions
    ) -> None:
        repo = SqliteUsageRepository(sessions)
        repo.record(self.row(NOW - timedelta(hours=3), outcome=Outcome.FAILED))  # too old
        repo.record(self.row(NOW - timedelta(minutes=30)))
        repo.record(self.row(NOW - timedelta(minutes=20), outcome=Outcome.FAILED))
        repo.record(self.row(NOW - timedelta(minutes=10), outcome=Outcome.TIMEOUT))
        health = repo.health(NOW)["nvidia:m1"]
        assert health.last_outcome == "timeout"
        assert health.failures_last_hour == 2
        assert health.last_ok_at == NOW - timedelta(minutes=30)

    def test_prune_removes_only_old_rows(self, sessions: Sessions) -> None:
        repo = SqliteUsageRepository(sessions)
        repo.record(self.row(NOW - timedelta(days=100)))
        repo.record(self.row(NOW))
        assert repo.prune(NOW - timedelta(days=90)) == 1
        assert len(repo.recent(10)) == 1

    def test_a_model_timeout_round_trips(self, sessions: Sessions) -> None:
        repo = SqliteAiRepository(sessions)
        repo.save_provider(Provider("p", "P", Kind.OPENAI_COMPATIBLE, "p_api_key", "https://p/v1"))
        repo.save_model(ModelEntry("p", "a", "A", (Capability.CHAT,), timeout_s=45))
        repo.save_model(ModelEntry("p", "b", "B", (Capability.CHAT,)))
        found = {m.model_id: m.timeout_s for m in repo.models()}
        assert found == {"a": 45, "b": None}

    def test_local_midnight_splits_the_day(self, sessions: Sessions) -> None:
        repo = SqliteUsageRepository(sessions)
        midnight = datetime(2026, 11, 28, 18, 30, tzinfo=UTC)  # 00:00 on the 29th in India
        repo.record(self.row(midnight - timedelta(minutes=1)))
        repo.record(self.row(midnight + timedelta(minutes=1)))
        assert repo.totals(midnight).calls == 1


class TestDurableJobs:
    def _job(self, job_id: str, status: JobStatus = JobStatus.ASSIGNED, **more: object) -> Job:
        return Job(
            id=job_id,
            member="qa",
            title=job_id,
            brief="b",
            created_at=NOW,
            status=status,
            **more,  # type: ignore[arg-type]
        )

    def test_the_new_fields_round_trip(self, sessions: Sessions) -> None:
        repo = SqliteJobRepository(sessions)
        due = NOW + timedelta(days=2)
        repo.save(
            self._job(
                "j1",
                project="bazaar",
                priority=Priority.URGENT,
                deadline=due,
                depends_on=("a", "b"),
                expected_output="a report",
                attempt=2,
                retry_of="j0",
            )
        )
        back = repo.get("j1")
        assert back is not None
        assert (back.project, back.priority, back.deadline) == ("bazaar", Priority.URGENT, due)
        assert back.depends_on == ("a", "b")
        assert (back.expected_output, back.attempt, back.retry_of) == ("a report", 2, "j0")
        with sessions() as session:
            row = session.scalars(select(TeamJobRow)).one()
            assert (row.priority, row.project) == ("urgent", "bazaar")

    def test_old_status_names_read_as_the_new_ones_without_a_rewrite(
        self, sessions: Sessions
    ) -> None:
        repo = SqliteJobRepository(sessions)
        with sessions() as session, session.begin():
            for job_id, old in (
                ("o1", "queued"),
                ("o2", "working"),
                ("o3", "waiting"),
                ("o4", "done"),
            ):
                doc = {
                    "id": job_id,
                    "member": "qa",
                    "title": job_id,
                    "brief": "b",
                    "created_at": NOW.isoformat(),
                    "status": old,
                }
                session.add(TeamJobRow(id=job_id, member="qa", status=old, created_at=NOW, doc=doc))
        found = {j.id: j.status for j in repo.recent(10)}
        assert found == {
            "o1": JobStatus.ASSIGNED,
            "o2": JobStatus.IN_PROGRESS,
            "o3": JobStatus.WAITING_APPROVAL,
            "o4": JobStatus.COMPLETED,
        }
        assert {j.id for j in repo.by_status([JobStatus.ASSIGNED])} == {"o1"}
        assert {j.id for j in repo.open()} == {"o1", "o2", "o3"}
        with sessions() as session:
            stored = {r.id: r.status for r in session.scalars(select(TeamJobRow))}
        assert stored["o1"] == "queued"  # old rows are read, never rewritten

    def test_by_status_is_oldest_first(self, sessions: Sessions) -> None:
        repo = SqliteJobRepository(sessions)
        later = Job(id="b", member="qa", title="b", brief="b", created_at=NOW + timedelta(hours=1))
        repo.save(later.queued())
        repo.save(self._job("a"))
        assert [j.id for j in repo.by_status([JobStatus.ASSIGNED])] == ["a", "b"]

    def test_retries_and_the_overdue_flag_round_trip(self, sessions: Sessions) -> None:
        repo = SqliteJobRepository(sessions)
        first = self._job("a1", JobStatus.FAILED)
        repo.save(first)
        repo.save(self._job("a2", retry_of="a1", attempt=2, overdue_noted_at=NOW))
        repo.save(self._job("zz"))
        found = repo.retries_of("a1")
        assert [j.id for j in found] == ["a2"]
        assert found[0].overdue_noted_at == NOW


class TestEventLog:
    def test_an_event_round_trips_and_ids_never_go_back(self, sessions: Sessions) -> None:
        repo = SqliteEventRepository(sessions)
        first = repo.append(NOW, "task.created", "qa", "j1", "ghumr", {"title": "x", "n": 1})
        assert (first.id, first.at, first.member, first.project) == (1, NOW, "qa", "ghumr")
        assert first.data == {"title": "x", "n": 1}
        assert repo.after(0) == [first]
        # Pruned away completely, the next event still gets a higher id (survives restarts).
        assert repo.prune(NOW + timedelta(days=1)) == 1
        assert repo.last_id() == 0
        assert repo.append(NOW, "system.started", "", "", "", {}).id == 2

    def test_filtering_replay_and_newest(self, sessions: Sessions) -> None:
        repo = SqliteEventRepository(sessions)
        for n in range(6):
            repo.append(NOW, "task.failed" if n % 2 else "task.created", "", "", "", {"n": n})
        assert [e.id for e in repo.after(2)] == [3, 4, 5, 6]
        assert [e.id for e in repo.after(2, limit=2)] == [3, 4]
        assert [e.id for e in repo.newest(2, "task.failed")] == [4, 6]
        assert repo.last_id() == 6

    def test_old_events_are_pruned_by_age(self, sessions: Sessions) -> None:
        repo = SqliteEventRepository(sessions)
        repo.append(NOW - timedelta(days=40), "task.created", "", "", "", {})
        repo.append(NOW, "task.created", "", "", "", {})
        assert repo.prune(NOW - timedelta(days=30)) == 1
        assert [e.id for e in repo.after(0)] == [2]


class TestProjectWorkspaces:
    def test_workspace_fields_round_trip_and_blank_ones_are_filled_never_overwritten(
        self, sessions: Sessions
    ) -> None:
        repo = SqliteProjectRepository(sessions)
        repo.add_missing([Project(key="ghumr", name="Ghumr", objective="In development.")])
        old = {"ghumr": {"name": "Ghumr"}}
        seed = Project(
            key="ghumr",
            name="GHUMR",
            objective="Grow it.",
            site="https://ghumr.in",
            repo="ghumr",
            brand="ghumr",
            summary="The store.",
        )
        assert repo.add_missing([seed], old) == []
        found = repo.get("ghumr")
        assert found is not None
        assert (found.site, found.repo, found.brand, found.summary) == (
            "https://ghumr.in",
            "ghumr",
            "ghumr",
            "The store.",
        )
        assert found.name == "GHUMR"  # still the old seed value, so upgraded
        assert found.objective == "In development."  # never named as old: kept

        # Owner edits survive a later seeding.
        with sessions() as session, session.begin():
            row = session.get(ProjectRow, "ghumr")
            assert row is not None
            row.site, row.name = "https://owner.example", "My name"
        repo.add_missing([seed], old)
        again = repo.get("ghumr")
        assert again is not None
        assert (again.site, again.name) == ("https://owner.example", "My name")

    def test_memory_round_trips_per_project_pinned_first(self, sessions: Sessions) -> None:
        projects = SqliteProjectRepository(sessions)
        projects.add_missing(
            [
                Project(key="ghumr", name="GHUMR", objective=""),
                Project(key="bazaar", name="GHUMR Bazaar", objective=""),
            ]
        )
        repo = SqliteProjectMemoryRepository(sessions)
        first = repo.add("ghumr", MemoryKind.FACT, "one", "owner", NOW)
        second = repo.add("ghumr", MemoryKind.DECISION, "two", "qa", NOW)
        repo.add("bazaar", MemoryKind.NOTE, "other", "owner", NOW)
        assert (first.created_at, second.kind, second.source) == (NOW, MemoryKind.DECISION, "qa")
        assert [e.text for e in repo.for_project("ghumr")] == ["two", "one"]
        assert repo.set_pinned(first.id, pinned=True)
        assert [e.text for e in repo.for_project("ghumr")] == ["one", "two"]
        assert repo.count("ghumr") == 2
        assert repo.count("bazaar") == 1
        assert repo.remove(second.id)
        assert not repo.remove(second.id)
        assert repo.get(second.id) is None

    def test_events_can_be_read_per_project(self, sessions: Sessions) -> None:
        repo = SqliteEventRepository(sessions)
        for n, project in enumerate(["ghumr", "bazaar", "ghumr", ""]):
            repo.append(NOW, "task.created", "", "", project, {"n": n})
        assert [e.data["n"] for e in repo.for_project("ghumr")] == [0, 2]
        assert [e.data["n"] for e in repo.for_project("ghumr", 1)] == [2]

    def test_the_real_seed_upgrades_the_old_ghumr_row(self, sessions: Sessions) -> None:
        from aos.app.work.projects import SUPERSEDED, default_projects

        repo = SqliteProjectRepository(sessions)
        repo.add_missing(
            [
                Project(
                    key="ghumr",
                    name="Ghumr",
                    objective="In development. Objective not yet described.",
                )
            ]
        )
        repo.add_missing(default_projects(), SUPERSEDED)
        found = repo.get("ghumr")
        assert found is not None
        assert (found.name, found.site) == ("GHUMR", "https://ghumr.in")
        assert found.objective == "Grow ghumr.in, the GHUMR store."


class TestApprovalRepositoryRecent:
    def _ask(self, repo: SqliteApprovalRepository, n: int) -> Request:
        request = Request(
            id=f"r{n}",
            tool="repo.push",
            level=Level.APPROVAL,
            action="push",
            target="main",
            consequences="",
            requested_at=NOW + timedelta(minutes=n),
            fingerprint=f"f{n}",
        )
        repo.save(request)
        return request

    def test_recent_is_newest_first_and_honours_the_limit(self, sessions: Sessions) -> None:
        repo = SqliteApprovalRepository(sessions)
        for n in (2, 0, 3, 1):
            self._ask(repo, n)
        assert [r.id for r in repo.recent(10)] == ["r3", "r2", "r1", "r0"]
        assert [r.id for r in repo.recent(2)] == ["r3", "r2"]

    def test_recent_includes_every_outcome(self, sessions: Sessions) -> None:
        repo = SqliteApprovalRepository(sessions)
        repo.save(self._ask(repo, 0).refuse(NOW + timedelta(minutes=1), Channel.LOCAL_UI))
        self._ask(repo, 1)
        assert {r.outcome for r in repo.recent(10)} == {
            ApprovalOutcome.REFUSED,
            ApprovalOutcome.PENDING,
        }


class TestModelOverrideAndHistory:
    def test_override_replaces_and_comes_back_as_utc(self, sessions: Sessions) -> None:
        repo = SqliteAiRepository(sessions)
        at = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
        repo.set_override(Override("qa", "nvidia:a", at + timedelta(hours=1), at))
        repo.set_override(Override("qa", "nvidia:b", at + timedelta(hours=2), at))
        (found,) = repo.overrides()
        assert found == Override("qa", "nvidia:b", at + timedelta(hours=2), at)
        repo.delete_override("qa")
        assert repo.overrides() == []

    def test_history_newest_first_and_pruned(self, sessions: Sessions) -> None:
        repo = SqliteAiRepository(sessions)
        at = datetime(2026, 12, 5, tzinfo=UTC)
        for i in range(5):
            repo.add_history("qa", [f"nvidia:{i}"], at, "control center")
        repo.add_history("chief", ["nvidia:x"], at, "seed")
        repo.prune_history("qa", 3)
        rows = repo.history("qa")
        assert [r.refs for r in rows] == [("nvidia:4",), ("nvidia:3",), ("nvidia:2",)]
        assert repo.history_entry(rows[0].id) == rows[0]
        assert len(repo.history("chief")) == 1

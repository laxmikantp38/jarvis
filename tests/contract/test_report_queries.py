"""The queries the reports read: jobs by when they finished, model calls since a moment.

Boundaries are timezone-aware on the way in and must compare correctly with what SQLite
stored without a zone.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.models import Base
from aos.adapters.persistence.sqlite.studio_repository import SqliteJobRepository
from aos.adapters.persistence.sqlite.trigger_repository import SqliteTriggerRepository
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.domain.ai.usage import Attempt, Outcome
from aos.domain.scheduling.trigger import Channel, Kind
from aos.domain.team.job import Job, JobStatus

KOLKATA = timezone(timedelta(hours=5, minutes=30))
BOUNDARY = datetime(2026, 11, 22, 0, 0, tzinfo=KOLKATA)  # local midnight, 18:30 UTC the day before


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    created = create_sqlite_engine(tmp_path / "t.db")
    Base.metadata.create_all(created)
    yield created
    created.dispose()


def a_job(id: str, status: JobStatus, finished: datetime | None, created: datetime) -> Job:
    return Job(
        id=id,
        member="qa",
        title=id,
        brief="",
        created_at=created,
        status=status,
        finished_at=finished,
    )


def test_jobs_are_found_by_when_they_finished_with_an_aware_boundary(engine: Engine) -> None:
    repo = SqliteJobRepository(session_factory(engine))
    long_ago = BOUNDARY - timedelta(days=60)
    repo.save(a_job("inside", JobStatus.COMPLETED, BOUNDARY + timedelta(minutes=1), long_ago))
    repo.save(a_job("on", JobStatus.FAILED, BOUNDARY, long_ago))
    repo.save(a_job("before", JobStatus.COMPLETED, BOUNDARY - timedelta(seconds=1), BOUNDARY))
    repo.save(a_job("running", JobStatus.IN_PROGRESS, None, BOUNDARY))
    repo.save(a_job("cancelled", JobStatus.CANCELLED, BOUNDARY + timedelta(hours=1), BOUNDARY))

    found = {j.id for j in repo.finished_since(BOUNDARY)}
    assert found == {"inside", "on"}, "completed or failed, finished at or after the boundary"
    # The same instant written in UTC gives the same answer.
    assert {j.id for j in repo.finished_since(BOUNDARY.astimezone(UTC))} == found
    assert replace(a_job("x", JobStatus.COMPLETED, None, BOUNDARY)).id == "x"


def test_model_calls_since_a_moment_come_newest_first_and_a_cap_keeps_the_newest(
    engine: Engine,
) -> None:
    repo = SqliteUsageRepository(session_factory(engine))
    for minutes in (-2, 0, 5, 10):
        repo.record(
            Attempt(
                at=BOUNDARY + timedelta(minutes=minutes),
                member="qa",
                job_id=f"j{minutes}",
                provider_id="p",
                model_id="m",
                outcome=Outcome.OK,
            )
        )
    found = repo.attempts_since(BOUNDARY)
    assert [a.job_id for a in found] == ["j10", "j5", "j0"], "the boundary itself is included"
    assert [a.job_id for a in repo.attempts_since(BOUNDARY.astimezone(UTC), limit=2)] == [
        "j10",
        "j5",
    ]


def test_a_stored_kind_or_channel_this_version_does_not_know_falls_back(engine: Engine) -> None:
    triggers = SqliteTriggerRepository(session_factory(engine))
    with engine.begin() as connection:
        connection.execute(
            text(
                'INSERT INTO "trigger" (key, title, body, at, days, notification_class, enabled,'
                " kind, channel) VALUES ('odd', 'Odd', 'Odd', '06:00:00', '0,1,2,3,4,5,6',"
                " 'normal', 1, 'newfangled', 'carrier-pigeon')"
            )
        )
    found = triggers.all()
    assert [t.key for t in found] == ["odd"]
    assert found[0].kind is Kind.ALARM and found[0].channel is Channel.TELEGRAM

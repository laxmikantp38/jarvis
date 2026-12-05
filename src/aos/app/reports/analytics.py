"""Reports & Analytics: the numbers behind the page, from real jobs, model calls and videos.

Plain functions over lists the caller has already read, so nothing here touches a
database and every figure can be checked by hand. A figure with nothing behind it is
`None` (the page says so) rather than a zero that looks like a measurement.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from aos.domain.ai.usage import Attempt
from aos.domain.marketing.asset import Asset, AssetKind
from aos.domain.team.job import Job, JobStatus
from aos.domain.work.project import resolve_key

RANGES = (7, 30, 90)
DEFAULT_RANGE = 30
QA_MEMBER = "qa"
NO_WORKSPACE = "none"


@dataclass(frozen=True, slots=True)
class Person:
    key: str
    name: str
    initials: str
    colour: str


def range_of(asked: int) -> int:
    """The chosen number of days, or the default when it is not one the page offers."""
    return asked if asked in RANGES else DEFAULT_RANGE


def window_start(now: datetime, zone: ZoneInfo, days: int) -> datetime:
    """Local midnight of the first of the `days` days ending today: every figure starts here."""
    first = now.astimezone(zone).date() - timedelta(days=days - 1)
    return datetime.combine(first, time.min, tzinfo=zone).astimezone(UTC)


def _in_project(job: Job, project: str) -> bool:
    return project == "all" or resolve_key(job.project) == project


def _finished_between(job: Job, start: datetime, end: datetime) -> bool:
    return job.finished_at is not None and start <= job.finished_at <= end


def report(  # noqa: PLR0913 - the lists a report is built from, all keyword-only
    *,
    jobs: list[Job],
    attempts: list[Attempt],
    assets: list[Asset],
    people: list[Person],
    project: str,
    brand_of: str,
    projects: dict[str, str],
    now: datetime,
    zone: ZoneInfo,
    days: int,
) -> dict[str, Any]:
    """One chosen range (7, 30 or 90 days) for one workspace, or for all of them."""
    start = window_start(now, zone, days)
    mine = [j for j in jobs if _in_project(j, project)]
    done = [j for j in mine if j.status is JobStatus.COMPLETED and _finished_between(j, start, now)]
    failed = [j for j in mine if j.status is JobStatus.FAILED and _finished_between(j, start, now)]
    qa_ok = sum(1 for j in done if j.member == QA_MEMBER)
    qa_bad = sum(1 for j in failed if j.member == QA_MEMBER)
    videos = [
        a
        for a in assets
        if a.kind is AssetKind.VIDEO
        and a.created_at >= start
        and (project == "all" or (brand_of and a.brand == brand_of))
    ]
    calls = _calls_for(attempts, jobs, project, start)
    return {
        "range": days,
        "ranges": list(RANGES),
        "project": project,
        "since": start.isoformat(),
        "kpis": {
            "tasks_completed": len(done),
            "tasks_failed": len(failed),
            "qa_runs": qa_ok + qa_bad,
            "qa_completion_rate": round(100 * qa_ok / (qa_ok + qa_bad), 1)
            if qa_ok + qa_bad
            else None,
            "videos_made": len(videos),
            "model_calls": len(calls),
            "model_tokens": sum(a.input_tokens + a.output_tokens for a in calls),
            "model_cost_usd": round(sum(a.cost_usd for a in calls), 4),
        },
        "previous": _previous(
            mine=mine,
            assets=assets,
            project=project,
            brand_of=brand_of,
            start=start,
            before=window_start(now, zone, 2 * days),
        ),
        "trend": _trend(done, failed, now, zone, days),
        "by_workspace": _by_workspace(done, projects),
        "performers": _performers(done, failed, people),
        "empty": not (done or failed or videos or calls),
    }


def _previous(  # noqa: PLR0913 - the same lists, for the window just before the chosen one
    *,
    mine: list[Job],
    assets: list[Asset],
    project: str,
    brand_of: str,
    start: datetime,
    before: datetime,
) -> dict[str, Any]:
    """The headline figures for the equal-length window just before this one (the change chips)."""
    end = start - timedelta(microseconds=1)
    done = [
        j for j in mine if j.status is JobStatus.COMPLETED and _finished_between(j, before, end)
    ]
    failed = [j for j in mine if j.status is JobStatus.FAILED and _finished_between(j, before, end)]
    qa_ok = sum(1 for j in done if j.member == QA_MEMBER)
    qa_bad = sum(1 for j in failed if j.member == QA_MEMBER)
    videos = [
        a
        for a in assets
        if a.kind is AssetKind.VIDEO
        and before <= a.created_at < start
        and (project == "all" or (brand_of and a.brand == brand_of))
    ]
    return {
        "tasks_completed": len(done),
        "qa_completion_rate": round(100 * qa_ok / (qa_ok + qa_bad), 1) if qa_ok + qa_bad else None,
        "videos_made": len(videos),
    }


def _calls_for(
    attempts: list[Attempt], jobs: list[Job], project: str, start: datetime
) -> list[Attempt]:
    """Model calls in range; for one workspace only those made for one of its jobs."""
    inside = [a for a in attempts if a.at >= start]
    if project == "all":
        return inside
    wanted = {j.id for j in jobs if _in_project(j, project)}
    return [a for a in inside if a.job_id in wanted]


def _trend(
    done: list[Job], failed: list[Job], now: datetime, zone: ZoneInfo, days: int
) -> list[dict[str, Any]]:
    today = now.astimezone(zone).date()
    completed = Counter(j.finished_at.astimezone(zone).date() for j in done if j.finished_at)
    broken = Counter(j.finished_at.astimezone(zone).date() for j in failed if j.finished_at)
    out = []
    for back in range(days - 1, -1, -1):
        day = today - timedelta(days=back)
        out.append({"day": day.isoformat(), "completed": completed[day], "failed": broken[day]})
    return out


def _by_workspace(done: list[Job], projects: dict[str, str]) -> list[dict[str, Any]]:
    counts = Counter(resolve_key(j.project) or NO_WORKSPACE for j in done)
    rows = [
        {
            "key": key,
            "name": projects.get(key, "No workspace" if key == NO_WORKSPACE else key),
            "completed": n,
        }
        for key, n in counts.items()
    ]
    return sorted(rows, key=lambda r: (-int(r["completed"]), str(r["name"])))


def _performers(done: list[Job], failed: list[Job], people: list[Person]) -> list[dict[str, Any]]:
    won, lost = Counter(j.member for j in done), Counter(j.member for j in failed)
    rows = []
    for person in people:
        finished = won[person.key] + lost[person.key]
        if not finished:
            continue
        rows.append(
            {
                "key": person.key,
                "name": person.name,
                "initials": person.initials,
                "colour": person.colour,
                "completed": won[person.key],
                "failed": lost[person.key],
                "success_rate": round(100 * won[person.key] / finished, 1),
            }
        )
    return sorted(rows, key=lambda r: (-int(r["completed"]), str(r["name"])))

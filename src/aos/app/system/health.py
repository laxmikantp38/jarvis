"""One honest answer to "is it running properly": the checks behind `GET /api/health`.

Read-only: nothing here changes state. Each check says ok, warn or fail with a short reason,
and a check that itself raises is a fail, never a hole in the answer. The same stall rules
feed the watchdog, so what it reports and what this page shows cannot disagree.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aos.app.ai.usage import UsageService
from aos.app.system.loop import TickLoop
from aos.app.system.state import SystemState
from aos.app.team.queue import STALLED
from aos.app.team.team import Team
from aos.domain.ai.usage import Outcome
from aos.domain.team.job import Job, JobStatus
from aos.ports.channel import Channel

log = logging.getLogger(__name__)

OK, WARN, FAIL = "ok", "warn", "fail"
TICK_WARN = timedelta(seconds=90)
TICK_STALLED = timedelta(minutes=3)
JOB_STALL_AFTER = timedelta(minutes=30)
PAST_DEADLINE_STALL_AFTER = timedelta(minutes=5)
DISK_WARN_BYTES = 5 * 1024**3
DISK_LOW_BYTES = 2 * 1024**3
QUEUE_LONG = 25
MODEL_FAILURES = 3
HOUR_MINUTES = 60


@dataclass(frozen=True, slots=True)
class Check:
    key: str
    label: str
    status: str
    reason: str

    def as_json(self) -> dict[str, str]:
        return {"key": self.key, "label": self.label, "status": self.status, "reason": self.reason}


def last_activity(job: Job) -> datetime | None:
    """The newest step or event on a job; the stall note itself does not count as activity."""
    moments = [s.at for s in job.steps if s.kind != STALLED]
    if job.started_at is not None:
        moments.append(job.started_at)
    return max(moments) if moments else None


def stalled_jobs(jobs: list[Job], now: datetime) -> list[tuple[Job, timedelta]]:
    """In-progress jobs silent for too long, with how long.

    Silent for 30 minutes; or, once past its deadline, for 5. Never killed: this only reports.
    """
    found = []
    for job in jobs:
        if job.status is not JobStatus.IN_PROGRESS:
            continue
        seen = last_activity(job)
        if seen is None:
            continue
        idle = now - seen
        limit = JOB_STALL_AFTER
        if job.deadline is not None and now > job.deadline:
            limit = PAST_DEADLINE_STALL_AFTER
        if idle > limit:
            found.append((job, idle))
    return found


def minutes(gap: timedelta) -> str:
    total = max(0, int(gap.total_seconds() // 60))
    return (
        f"{total // HOUR_MINUTES} h {total % HOUR_MINUTES} min"
        if total >= HOUR_MINUTES
        else f"{total} min"
    )


class HealthService:
    def __init__(  # noqa: PLR0913 - the things it looks at, all injected
        self,
        *,
        now: Callable[[], datetime],
        started_at: datetime,
        version: str,
        probe_db: Callable[[], None],
        loop: TickLoop,
        team: Team,
        usage: UsageService,
        channels: list[Channel],
        telegram: Callable[[], tuple[bool, bool, str]],
        state: SystemState,
        disk_path: Path,
        extra: Callable[[], dict[str, Any]] = dict,
    ) -> None:
        self._now = now
        self._started_at = started_at
        self._version = version
        self._probe_db = probe_db
        self._loop = loop
        self._team = team
        self._usage = usage
        self._channels = channels
        self._telegram = telegram
        self._state = state
        self._disk_path = disk_path
        self._extra = extra
        """This computer's role and what it can do, added to the report."""

    @property
    def version(self) -> str:
        return self._version

    def disk_free(self) -> int:
        path = self._disk_path if self._disk_path.exists() else self._disk_path.parent
        return shutil.disk_usage(path).free

    def report(self) -> dict[str, Any]:
        checks = [
            self._guarded("database", "Database", self._database),
            self._guarded("scheduler", "Scheduler", self._scheduler),
            self._guarded("workers", "Workers", self._workers),
            self._guarded("model", "Last model call", self._model),
            self._guarded("telegram", "Telegram", self._telegram_check),
            self._guarded("disk", "Disk space", self._disk),
        ]
        now = self._now()
        state = self._state.state
        passed = sum(c.status == OK for c in checks)
        return {
            **self._extra(),
            "status": self._overall(checks),
            "version": self._version,
            "started_at": self._started_at.isoformat(),
            "uptime_seconds": max(0, int((now - self._started_at).total_seconds())),
            "paused": state.paused,
            "paused_since": state.since.isoformat() if state.since else "",
            "pause_alarms": state.pause_alarms,
            "checks": [c.as_json() for c in checks],
            "passed": passed,
            "total": len(checks),
            "percent": round(passed / len(checks) * 100),
        }

    @staticmethod
    def _overall(checks: list[Check]) -> str:
        core = {c.key: c.status for c in checks if c.key in {"database", "scheduler"}}
        if FAIL in core.values():
            return "down"
        return "ok" if all(c.status == OK for c in checks) else "degraded"

    @staticmethod
    def _guarded(key: str, label: str, check: Callable[[], Check]) -> Check:
        try:
            return check()
        except Exception as failure:
            log.warning("health check %s failed to run", key, exc_info=True)
            return Check(key, label, FAIL, f"could not be checked: {type(failure).__name__}")

    # --- the checks -----------------------------------------------------------

    def _database(self) -> Check:
        try:
            self._probe_db()
        except Exception as failure:
            return Check("database", "Database", FAIL, f"not reachable: {type(failure).__name__}")
        return Check("database", "Database", OK, "reachable")

    def _scheduler(self) -> Check:
        label = "Scheduler"
        if not self._loop.started:
            return Check("scheduler", label, OK, "starting")
        since = self._loop.last_tick or self._loop.started_at or self._now()
        age = self._now() - since
        seconds = int(age.total_seconds())
        if not self._loop.alive:
            return Check("scheduler", label, FAIL, f"loop stopped; last tick {seconds} s ago")
        if age > TICK_STALLED:
            return Check("scheduler", label, FAIL, f"no tick for {minutes(age)}")
        if age > TICK_WARN:
            return Check("scheduler", label, WARN, f"last tick {seconds} s ago")
        if self._loop.last_error:
            return Check("scheduler", label, WARN, f"last tick failed: {self._loop.last_error}")
        return Check("scheduler", label, OK, f"last tick {seconds} s ago")

    def _workers(self) -> Check:
        now = self._now()
        jobs = self._team.wiring.jobs.open()
        queued = sum(j.status is JobStatus.ASSIGNED for j in jobs)
        running = [j for j in jobs if j.status is JobStatus.IN_PROGRESS]
        starts = [j.started_at for j in running if j.started_at is not None]
        oldest = f", oldest {minutes(now - min(starts))}" if starts else ""
        said = f"{queued} queued, {len(running)} running{oldest}"
        if self._state.paused:
            said += " (paused)"
        stalled = stalled_jobs(jobs, now)
        if stalled:
            return Check("workers", "Workers", WARN, f"{said}; {len(stalled)} stalled")
        if queued > QUEUE_LONG:
            return Check("workers", "Workers", WARN, f"{said}; the queue is long")
        return Check("workers", "Workers", OK, said)

    def _model(self) -> Check:
        recent = self._usage.recent(MODEL_FAILURES)
        if not recent:
            return Check("model", "Last model call", OK, "no calls yet")
        last = recent[0]
        age = minutes(self._now() - last.at)
        said = f"{last.provider_id}:{last.model_id} {last.outcome.value} {age} ago"
        if last.outcome is Outcome.OK:
            return Check("model", "Last model call", OK, said)
        failing = len(recent) == MODEL_FAILURES and all(a.outcome is not Outcome.OK for a in recent)
        return Check("model", "Last model call", FAIL if failing else WARN, said)

    def _telegram_check(self) -> Check:
        live, configured, why = self._telegram()
        if not live:
            return Check("telegram", "Telegram", OK, "not used in this environment")
        channel = next((c for c in self._channels if c.name == "telegram"), None)
        if channel is None:
            return Check("telegram", "Telegram", FAIL if configured else WARN, why)
        if getattr(channel, "standby", False):
            return Check("telegram", "Telegram", OK, "standby: the main computer reads it")
        if getattr(channel, "connected", True) is False:
            return Check("telegram", "Telegram", FAIL, "polling is not running")
        return Check("telegram", "Telegram", OK, "connected")

    def _disk(self) -> Check:
        free = self.disk_free()
        said = f"{free / 1024**3:.1f} GB free"
        if free < DISK_LOW_BYTES:
            return Check("disk", "Disk space", FAIL, f"{said}; below 2 GB")
        if free < DISK_WARN_BYTES:
            return Check("disk", "Disk space", WARN, said)
        return Check("disk", "Disk space", OK, said)

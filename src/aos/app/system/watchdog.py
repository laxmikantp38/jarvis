"""The watchdog: a daemon thread that looks every 30 seconds and tells the owner what is wrong.

Three things are watched: a scheduler that stopped ticking, a job that went quiet, and a disk
that is nearly full. It only ever reports and, for a dead scheduler loop, restarts the loop.
It never kills or deletes a job. Each problem is reported once, then not again for an hour at
the soonest, so a stuck job is one message and not a stream.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from aos.app.system.health import (
    DISK_LOW_BYTES,
    TICK_STALLED,
    minutes,
    stalled_jobs,
)
from aos.app.system.loop import TickLoop
from aos.app.team.team import Team

log = logging.getLogger(__name__)

INTERVAL_SECONDS = 30.0
REPEAT_AFTER = timedelta(hours=1)

Alert = Callable[[str, str, str], None]
"""(issue key, title, body) - how a problem reaches the owner, in the app and on the phone."""


class Watchdog:
    def __init__(  # noqa: PLR0913 - the things it looks at, all injected
        self,
        *,
        now: Callable[[], datetime],
        loop: TickLoop,
        team: Team,
        disk_free: Callable[[], int],
        alert: Alert,
        interval: float = INTERVAL_SECONDS,
    ) -> None:
        self._now = now
        self._loop = loop
        self._team = team
        self._disk_free = disk_free
        self._alert = alert
        self.limits: Callable[[], list[tuple[str, str, str]]] = lambda: []
        """Processes that grew too large (`limits.Limits`); set once the voice runs."""
        self._interval = interval
        self._sent: dict[str, datetime] = {}
        self._active: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="watchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.check()
            except Exception:  # the watchman must not be the thing that dies
                log.exception("the watchdog could not finish a check")

    def check(self) -> list[str]:
        """One pass. Returns the issues reported in it (empty when nothing new)."""
        raised: list[str] = []
        raised += self._check_scheduler()
        raised += self._check_jobs()
        raised += self._check_disk()
        for key, title, body in self.limits():
            if self._tell(key, title, body, episode=False):
                raised.append(key)
        return raised

    # --- what it looks at ------------------------------------------------------

    def _check_scheduler(self) -> list[str]:
        key = "scheduler"
        if not self._loop.started:
            return []
        since = self._loop.last_tick or self._loop.started_at or self._now()
        age = self._now() - since
        if age <= TICK_STALLED:
            self._active.discard(key)
            return []
        log.warning("the scheduler has not ticked for %s", minutes(age))
        restarted = self._loop.restart_if_dead()
        if self._loop.last_error and not restarted:
            body = (
                f"The scheduler has not ticked for {minutes(age)}: "
                f"every tick is failing: {self._loop.last_error}"
            )
        elif restarted:
            body = f"The scheduler stopped ticking for {minutes(age)}. I restarted its loop."
        else:
            body = (
                f"The scheduler has not ticked for {minutes(age)} and is stuck in a step. "
                "It is not safe to restart it while it is running; check the log."
            )
        return [key] if self._tell(key, "Scheduler stalled", body, episode=True) else []

    def _check_jobs(self) -> list[str]:
        raised: list[str] = []
        open_jobs = self._team.wiring.jobs.open()
        alive = {f"job:{j.id}" for j in open_jobs}
        for key in [k for k in (*self._sent, *self._active) if k.startswith("job:")]:
            if key not in alive:  # the job is over: forget it
                self._sent.pop(key, None)
                self._active.discard(key)
        for job, idle in stalled_jobs(open_jobs, self._now()):
            key = f"job:{job.id}"
            detail = f"no progress for {minutes(idle)}"
            if not self._team.flag_stalled(job.id, detail):
                continue  # already marked; once per job, however often it is looked at
            who = f"{job.title[:80]} ({job.member}, job {job.id})"
            body = f"{who} has made {detail}. It is still running."
            if self._tell(key, "Job looks stuck", body, episode=False):
                raised.append(key)
        return raised

    def _check_disk(self) -> list[str]:
        key = "disk"
        free = self._disk_free()
        if free >= DISK_LOW_BYTES:
            self._active.discard(key)
            return []
        body = f"Only {free / 1024**3:.1f} GB is free on the data drive. Free some space soon."
        return [key] if self._tell(key, "Disk space is low", body, episode=True) else []

    # --- telling -----------------------------------------------------------------

    def _tell(self, key: str, title: str, body: str, *, episode: bool) -> bool:
        """Send once. An episode (still bad on the next look) is not repeated until it clears."""
        now = self._now()
        if episode and key in self._active:
            return False
        last = self._sent.get(key)
        if last is not None and now - last < REPEAT_AFTER:
            return False  # too soon; not marked active, so it can still be said once the hour is up
        self._sent[key] = now
        self._active.add(key)
        try:
            self._alert(key, title, body)
        except Exception:
            log.warning("could not send the %s alert", key, exc_info=True)
        return True

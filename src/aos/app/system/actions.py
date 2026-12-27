"""Pause, resume and emergency stop: the owner's hand on the whole system.

A pause is a persisted switch plus the job engine's own pause for what is running. The
scheduler, the marketing autopilot and the workers each read the switch where they act, so
this module never reaches into them. Running jobs finish their current step and then park as
paused; queued jobs simply wait. Resume lifts the switch and puts back what the pause held.

Nothing here deletes anything. The emergency stop is a pause, then the existing cancel on every
open top-level job, then silence for a ringing alarm.

The header shows the same switch as ON / PAUSING / OFF (`power`). Turning on releases the
messages the switch held and tells the owner, once, what was missed while off.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from aos.app.intake.slash import apply_to_jobs
from aos.app.scheduling.waking import Waking
from aos.app.system.power import Missed, Power, power_of
from aos.app.system.state import PauseState, SystemState
from aos.app.team.shared import TeamError
from aos.app.team.team import Team
from aos.domain.team.job import Job, JobStatus
from aos.domain.work.event import Event, EventType
from aos.ports.persistence.work import EventStore

log = logging.getLogger(__name__)

FAILED_LOOKBACK = 200
"""How far back the job board is read for failures while off."""
_WAITING = {JobStatus.CREATED, JobStatus.ASSIGNED}


@dataclass(frozen=True, slots=True)
class ActionResult:
    ok: bool
    message: str
    paused: bool
    jobs: int = 0

    def as_json(self) -> dict[str, object]:
        return {"ok": self.ok, "message": self.message, "paused": self.paused, "jobs": self.jobs}


class SystemActions:
    def __init__(  # noqa: PLR0913 - the parts a pause reaches, all injected
        self,
        *,
        state: SystemState,
        team: Team,
        waking: Waking,
        events: EventStore,
        announce: Callable[[str, dict[str, object]], None],
        now: Callable[[], datetime],
        on_resume: Callable[[], object] | None = None,
        release_held: Callable[[], object] | None = None,
        tell_owner: Callable[[str, str], None] | None = None,
        zone: ZoneInfo | None = None,
    ) -> None:
        self.state = state
        self._team = team
        self._waking = waking
        self._events = events
        self._announce = announce
        self._now = now
        self._on_resume = on_resume
        self._release_held = release_held
        self._tell_owner = tell_owner
        """(once-key, text) to the owner's phone; the interface hears it on the live feed."""
        self._zone = zone
        self._lock = threading.RLock()  # one of pause, resume and stop at a time
        self.on_emergency: list[Callable[[], object]] = []
        """What else the emergency stop halts: music and a running browser call."""

    def power(self) -> Power:
        """ON, PAUSING (with how many still finish their step) or OFF."""
        state = self.state.state
        running = len(self._team.running_job_ids()) if state.paused else 0
        return power_of(paused=state.paused, since=state.since, running=running)

    # --- the three actions ----------------------------------------------------

    def pause(self, *, pause_alarms: bool = False, by: str = "owner") -> ActionResult:
        with self._lock:
            return self._pause(pause_alarms, by)

    def resume(self, *, by: str = "owner") -> ActionResult:
        with self._lock:
            return self._resume(by)

    def emergency_stop(self, *, by: str = "owner") -> ActionResult:
        """Pause everything, cancel every open top-level job, silence a ringing alarm."""
        with self._lock:
            return self._emergency_stop(by)

    def _pause(self, pause_alarms: bool, by: str) -> ActionResult:
        was = self.state.paused
        self.state.pause(self._now(), pause_alarms=pause_alarms)  # first: nothing new starts
        pause_alarms = self.state.state.pause_alarms  # an earlier pause's choice is kept
        if pause_alarms:
            self._waking.acknowledge()  # nothing keeps sounding through a pause that holds alarms
        held = self._hold_running()
        extra = " Alarms are paused too." if pause_alarms else " Alarms still ring."
        if was:
            message = f"Already paused.{extra}"
        else:
            message = (
                f"Paused. The schedule, the marketing run and new jobs are on hold; "
                f"{held} running job{'s' if held != 1 else ''} will park after the current step."
                f"{extra}"
            )
            self._record(EventType.SYSTEM_PAUSED, by, held=held, pause_alarms=pause_alarms)
        return ActionResult(True, message, paused=True, jobs=held)

    def _resume(self, by: str) -> ActionResult:
        before = self.state.state
        if not before.paused:
            return ActionResult(True, "Nothing is paused.", paused=False)
        waiting = self._waiting()
        # Held jobs go back in the queue while the switch is still on, so none of them starts
        # alone ahead of the rest; then the switch lifts and the queue runs in its own order.
        resumed = self._release(before.since)
        missed = Missed(before.since, before.skipped_names, resumed + waiting, self._failed(before))
        self.state.resume()
        self._team.kick()
        for step, what in ((self._on_resume, "catching up"), (self._release_held, "releasing")):
            if step is None:
                continue
            try:
                step()  # what was held back and is still due goes out now
            except Exception:
                log.warning("%s after the pause failed", what, exc_info=True)
        report = missed.says(self._zone)
        self._record(EventType.SYSTEM_RESUMED, by, resumed=resumed, report=report)
        # A Telegram /resume gets the report as its reply; anything else also sends it there.
        if self._tell_owner is not None and by != "telegram":
            try:
                stamp = before.since.isoformat() if before.since else "unknown"
                self._tell_owner(f"power-report:{stamp}", report)
            except Exception:
                log.warning("could not send the report on turning on", exc_info=True)
        noun = f"{resumed} job{'s' if resumed != 1 else ''}"
        return ActionResult(
            True, f"Resumed. {noun} back in the queue. {report}", paused=False, jobs=resumed
        )

    def _emergency_stop(self, by: str) -> ActionResult:
        self.state.pause(self._now())
        self._hold_running()
        for stop in self.on_emergency:
            try:
                stop()
            except Exception:
                log.warning("part of the emergency stop failed", exc_info=True)
        cancelled = apply_to_jobs(self._team, "cancel")
        silenced = self._waking.acknowledge() is not None
        self._record(
            EventType.SYSTEM_EMERGENCY_STOP,
            by,
            cancelled=cancelled,
            alarm_silenced=silenced,
        )
        message = (
            f"Emergency stop: paused everything and cancelled {cancelled} "
            f"job{'s' if cancelled != 1 else ''}."
            + (" The ringing alarm is silenced." if silenced else "")
            + " Say /resume when you are ready to start again."
        )
        return ActionResult(True, message, paused=True, jobs=cancelled)

    # --- the parts ---------------------------------------------------------------

    def _hold_running(self) -> int:
        """Ask every running job to park after its current step, through the engine's pause."""
        held = 0
        for job_id in self._team.running_job_ids():
            try:
                self._team.pause(job_id)
                held += 1
            except TeamError:
                log.info("could not pause job %s", job_id, exc_info=True)
        return held

    def _release(self, since: datetime | None) -> int:
        """Resume what this pause held: jobs that parked, or were asked to, since it began."""
        resumed = 0
        for job in self._team.wiring.jobs.open():
            if not self._held_by_pause(job, since):
                continue
            try:
                self._team.resume(job.id)
                resumed += 1
            except TeamError:
                log.info("could not resume job %s", job.id, exc_info=True)
        return resumed

    def _waiting(self) -> int:
        """Queued jobs that simply waited out the pause."""
        try:
            return sum(1 for job in self._team.wiring.jobs.open() if job.status in _WAITING)
        except Exception:
            log.info("could not count the queued jobs", exc_info=True)
            return 0

    def _failed(self, before: PauseState) -> int:
        """Jobs that failed since the switch went off, from the job board."""
        since = before.since
        if since is None:
            return 0
        try:
            recent = self._team.wiring.jobs.recent(FAILED_LOOKBACK)
        except Exception:
            log.info("could not read the job board", exc_info=True)
            return 0
        return sum(
            1
            for job in recent
            if job.status is JobStatus.FAILED and job.finished_at and job.finished_at >= since
        )

    def _held_by_pause(self, job: Job, since: datetime | None) -> bool:
        if since is None:
            return False
        if job.status is JobStatus.PAUSED:
            stops = [s.at for s in job.steps if s.kind == "paused"]
            return bool(stops) and max(stops) >= since
        # asked to pause but still finishing its step
        return job.status is JobStatus.IN_PROGRESS and self._team.stopping(job.id)

    def _record(self, kind: EventType, by: str, **detail: object) -> None:
        """The owner's audit log, and the live feed the interface shows."""
        now = self._now()
        try:
            self._events.append(
                Event(
                    id=str(uuid.uuid4()),
                    type=kind,
                    occurred_at=now,
                    recorded_at=now,
                    payload={"by": by, **{k: str(v) for k, v in detail.items()}},
                )
            )
        except Exception:
            log.warning("could not write %s to the audit log", kind.value, exc_info=True)
        # No event type of its own: the feed's existing "health changed" says what happened.
        self._announce(
            "system.health_changed", {"kind": kind.value.split(".", 1)[1], "by": by, **detail}
        )

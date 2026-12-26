"""Limits and the log line for work one member hands to another; a mixin of `Team`, split out.

A member can only hand work down or across (the team refuses a loop), but two members could
still keep sending each other small jobs. Two caps stop that: how many hands a chain of
jobs may pass through, and how many hand-offs one member may make in an hour. Each hand-off is
written to the activity log, who asked whom, so the owner can see the conversation.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from aos.app.team.shared import TeamError, Wiring
from aos.domain.team.job import Job
from aos.domain.team.members import Member

log = logging.getLogger(__name__)

HOUR = timedelta(hours=1)
RECENT_JOBS = 300
"""How many of the newest jobs are looked at when counting the last hour."""
_CHAIN_LIMIT = 50


class Handoffs:
    wiring: Wiring

    if TYPE_CHECKING:

        def job(self, job_id: str) -> Job | None: ...

        def member(self, key: str) -> Member | None: ...

    def _depth_of(self, parent: Job | None) -> int:
        """How many jobs sit above a new one: its requester's job and everything over it."""
        depth = 0
        while parent is not None and depth < _CHAIN_LIMIT:
            depth += 1
            parent = self.job(parent.parent) if parent.parent else None
        return depth

    def _refuse_runaway(self, who: Member, parent: Job | None) -> None:
        """No new hand-off past the depth cap, or from a member over their hourly cap."""
        if parent is None:
            return  # the owner's own request is never limited here
        wiring = self.wiring
        if self._depth_of(parent) >= wiring.max_handoff_depth:
            msg = (
                f"this chain of hand-offs is already {wiring.max_handoff_depth} jobs deep; "
                f"do it yourself or tell him what is missing instead of asking {who.name}"
            )
            raise TeamError(msg)
        since = wiring.now() - HOUR
        made = sum(
            1
            for j in wiring.jobs.recent(RECENT_JOBS)
            if j.created_at >= since and not j.qa_for and self._asked_by(j) == parent.member
        )
        if made >= wiring.max_handoffs_per_hour:
            msg = (
                f"{self._name(parent.member)} has already handed over {made} jobs this hour "
                f"(the limit is {wiring.max_handoffs_per_hour}); wait, or ask him"
            )
            raise TeamError(msg)

    def _asked_by(self, job: Job) -> str:
        """The member who handed this job over; empty for the owner's own request."""
        parent = self.job(job.parent) if job.parent else None
        return parent.member if parent is not None else ""

    def requester_of(self, job: Job) -> str:
        """The member key who asked for `job`, or empty when the owner or a schedule did."""
        return self._asked_by(job)

    def _name(self, key: str) -> str:
        found = self.member(key)
        return found.name if found is not None else key

    def _announce_handoff(self, job: Job, parent: Job | None) -> None:
        """One activity-log line: who asked whom for what. Never stops the hand-off."""
        bus = self.wiring.events
        if bus is None or parent is None:
            return
        try:
            bus.emit(
                "task.handed_off",
                member=parent.member,
                job_id=job.id,
                project=job.project,
                data={
                    "title": f"{self._name(parent.member)} asked {self._name(job.member)}: "
                    f"{job.title}",
                    "from": parent.member,
                    "to": job.member,
                    "parent": parent.id,
                },
            )
        except Exception:
            log.warning("could not log the hand-off for job %s", job.id, exc_info=True)

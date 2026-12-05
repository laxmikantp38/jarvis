"""`command.received`: the owner's words that started a job, for the activity log.

Emitted once the job exists, so the command carries its job id and every later event of the
job (and of the jobs it hands out) hangs under it. The text is masked for secrets and cut.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from typing import Any

from aos.common.logging_setup import redact
from aos.domain.events.entry import TEXT_LIMIT
from aos.domain.team.job import Job

log = logging.getLogger(__name__)

logged_channel: ContextVar[str] = ContextVar("logged_channel", default="")
"""Overrides the channel written to the log, for a client that rides another channel's path
(the service's own voice comes through the local interface but is logged as `voice-app`)."""


def command_received(team: Any, job: Job, channel: str, words: str) -> None:
    """Log the command behind `job`; a missing bus or a failure here never stops the job."""
    bus = getattr(getattr(team, "wiring", None), "events", None)
    if bus is None:
        return
    try:
        bus.emit(
            "command.received",
            member=job.member,
            job_id=job.id,
            project=job.project,
            data={
                "text": redact(words.strip())[:TEXT_LIMIT],
                "channel": logged_channel.get() or channel,
                "workspace": job.project,
                "member": job.member,
            },
        )
    except Exception:
        log.warning("could not log the command for job %s", job.id, exc_info=True)

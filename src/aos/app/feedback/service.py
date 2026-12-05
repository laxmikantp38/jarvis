"""The owner's ratings of replies, and the lessons a poor mark leaves in memory.

A rating is stored with whose reply it was, the workspace, the job, what was asked and
what was answered. A poor mark with a reason (or a correction) also becomes one memory
entry in that job's workspace, written as the owner's, so the relevance brief offers it
to later related work. Nothing else changes: no prompt, tool, permission or model setting
is ever adjusted from feedback.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol

from aos.app.work.project_memory import ProjectMemory
from aos.domain.team.conversation import ASSISTANT, Message
from aos.domain.team.feedback import (
    EXCERPT,
    MAX_REASON,
    POOR,
    WINDOWS,
    Feedback,
    FeedbackError,
    lesson_text,
    one_line,
    rating_of,
    tally,
)
from aos.domain.team.job import Job
from aos.domain.work.memory import MemoryKind, ProjectMemoryError
from aos.ports.persistence.feedback import FeedbackRepository

log = logging.getLogger(__name__)

GENERAL = "general"
"""The chief's general workspace: where a lesson about work with no workspace goes, if it exists."""
MATCHED = 200
"""Characters of a stored reply that must appear in a quoted message to name it."""
LOOKBACK = 200
"""Stored replies (and jobs) searched when a quoted message must be matched to one."""


class Replies(Protocol):
    """What the stored conversation offers to find a reply."""

    def get(self, message_id: int) -> Message | None: ...

    def reply_of_job(self, job_id: str) -> Message | None: ...

    def replies(self, limit: int) -> list[Message]: ...

    def for_job(self, job_id: str) -> Message | None: ...


class Jobs(Protocol):
    def get(self, job_id: str) -> Job | None: ...

    def recent(self, limit: int = 60) -> list[Job]: ...


@dataclass(frozen=True, slots=True)
class Recorded:
    feedback: Feedback
    lesson_in: str = ""
    """The workspace that now holds the lesson; empty when nothing was written to memory."""

    @property
    def note(self) -> str:
        if self.feedback.rating != POOR:
            return "Thanks, noted."
        if self.lesson_in:
            return f"Noted. The team will remember that in {self.lesson_in}."
        return "Noted."


@dataclass(frozen=True, slots=True)
class _Target:
    member: str
    project: str
    job_id: str
    message_id: int | None
    request: str
    reply: str


class FeedbackService:
    def __init__(  # noqa: PLR0913 - the stores it reads, each once
        self,
        repo: FeedbackRepository,
        memory: ProjectMemory,
        replies: Replies,
        jobs: Jobs,
        now: Callable[[], datetime],
        *,
        general: str = GENERAL,
    ) -> None:
        self._repo = repo
        self._memory = memory
        self._replies = replies
        self._jobs = jobs
        self._now = now
        self._general = general

    # --- writing -----------------------------------------------------------

    def record(
        self,
        rating: str,
        reason: str = "",
        *,
        message_id: int | None = None,
        job_id: str = "",
        correction: bool = False,
    ) -> Recorded:
        """Rate one reply, named by its stored message or its job. Rating it again replaces it."""
        wanted = rating_of(rating)
        why = one_line(reason, MAX_REASON)
        target = self._target(message_id, job_id)
        earlier = self._repo.find(job_id=target.job_id, message_id=target.message_id)
        if earlier is not None:
            stored = self._repo.update(
                replace(
                    earlier,
                    rating=wanted,
                    reason=why,
                    created_at=self._now(),
                    conversation_message_id=target.message_id,
                )
            )
        else:
            stored = self._repo.add(
                Feedback(
                    member=target.member,
                    rating=wanted,
                    created_at=self._now(),
                    project=target.project,
                    job_id=target.job_id,
                    conversation_message_id=target.message_id,
                    reason=why,
                    request_excerpt=one_line(target.request, EXCERPT),
                    reply_excerpt=one_line(target.reply, EXCERPT),
                )
            )
        return Recorded(stored, self._learn(stored, correction=correction))

    def add_reason(self, feedback_id: int, reason: str, *, correction: bool = False) -> Recorded:
        """The reason given after a poor mark (Telegram asks for it as a second message)."""
        found = self._repo.get(feedback_id)
        if found is None:
            msg = f"there is no rating {feedback_id}"
            raise FeedbackError(msg)
        stored = self._repo.update(replace(found, reason=one_line(reason, MAX_REASON)))
        return Recorded(stored, self._learn(stored, correction=correction))

    def _learn(self, feedback: Feedback, *, correction: bool) -> str:
        """A poor mark with a reason becomes one owner entry in the job's own workspace."""
        if feedback.rating != POOR or not feedback.reason:
            return ""
        scope = self._scope(feedback.project)
        if not scope:
            return ""
        kind = MemoryKind.DECISION if correction else MemoryKind.FAILED
        text = lesson_text(feedback.reason, feedback.request_excerpt, correction=correction)
        try:
            self._memory.remember(scope, text, kind.value, source="owner")
        except ProjectMemoryError as refused:
            if "already remembered" not in str(refused):
                log.warning("feedback %s not kept in memory: %s", feedback.id, refused)
                return ""
        return scope

    def _scope(self, project: str) -> str:
        """The job's workspace; with none, the general workspace if there is one; else none."""
        for key in (project, self._general):
            if not key:
                continue
            try:
                return self._memory.known(key).key
            except ProjectMemoryError:
                if key == project:
                    return ""  # a workspace that is gone: never spill into another one
        return ""

    # --- finding the reply -------------------------------------------------

    def _target(self, message_id: int | None, job_id: str) -> _Target:
        message: Message | None = None
        if message_id is not None:
            message = self._replies.get(message_id)
            if message is None or message.speaker != ASSISTANT:
                msg = f"there is no reply {message_id} to rate"
                raise FeedbackError(msg)
            job_id = message.job_id or job_id
        elif job_id:
            message = self._replies.reply_of_job(job_id)
        else:
            msg = "say which reply: a message id or a job id"
            raise FeedbackError(msg)
        job = self._jobs.get(job_id) if job_id else None
        if job is None and message is None:
            msg = f"there is no job {job_id} to rate"
            raise FeedbackError(msg)
        asked = self._replies.for_job(job_id) if job_id else None
        return _Target(
            member=job.member if job else message.member if message else "",
            project=(job.project if job else "") or (message.project if message else ""),
            job_id=job_id,
            message_id=message.id if message else None,
            request=asked.text if asked else job.brief if job else "",
            reply=message.text if message else job.result if job else "",
        )

    def find_reply(self, quoted: str) -> tuple[int | None, str] | None:
        """(message id, job id) of the stored reply a quoted message shows; None if unknown."""
        said = " ".join(quoted.split())
        if not said:
            return None
        for message in self._replies.replies(LOOKBACK):
            key = " ".join(message.text.split())[:MATCHED]
            if key and key in said:
                return message.id, message.job_id
        for job in self._jobs.recent(LOOKBACK):
            key = " ".join(job.result.split())[:MATCHED]
            if key and not job.parent and key in said:
                return None, job.id
        return None

    # --- reading -----------------------------------------------------------

    def stats(self) -> list[dict[str, object]]:
        """Per member: rated, poor and the poor rate over 7 and 30 days, and the newest reasons."""
        now = self._now()
        rows = self._repo.since(now - timedelta(days=max(WINDOWS)))
        return [m.as_json() for m in tally(rows, now)]

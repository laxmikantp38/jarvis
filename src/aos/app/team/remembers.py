"""What the team keeps of the owner's conversation: his lines, its replies, the thread."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from aos.app.team.conversation import spoken, thread_of
from aos.app.team.persona import MARK, doing_text, voice_of
from aos.app.team.presence import Line, Presences
from aos.domain.execution.approval import Request
from aos.domain.execution.brief import POST_MARK, brief_of, card_payload
from aos.domain.team.companion import MARKER
from aos.domain.team.conversation import OWNER, channel_of
from aos.domain.team.job import Job
from aos.domain.team.members import ASSISTANT, Member

if TYPE_CHECKING:
    from aos.app.team.shared import Wiring

CHAIN = 20
SEP = chr(10) * 2
CHAT_STYLE = (
    "\n\nHow to answer him in this conversation: short and natural, one to three sentences, "
    "friendly and in plain words. No headers and no long bullet lists unless he asks for "
    "detail. Say what you did or what you need, not how. This does not apply to files, "
    "reports or other work you produce."
)

log = logging.getLogger(__name__)


class Remembers:
    wiring: Wiring
    presence: Presences

    if TYPE_CHECKING:

        def job(self, job_id: str) -> Job | None: ...

    def _origin(self, job: Job) -> str:
        """The first job of a chain of retries: the one he actually spoke to."""
        current = job
        for _ in range(CHAIN):
            earlier = self.job(current.retry_of) if current.retry_of else None
            if earlier is None:
                break
            current = earlier
        return current.id if current.id != job.id else ""

    def talk_lines(self, member: str, limit: int = 60) -> list[Line]:
        """What was said with one member: the stored thread, or the live lines without one."""
        conversation = self.wiring.conversation
        if conversation is None:
            return self.presence.conversation(member, limit)
        return [
            Line(m.at, m.member, "you" if m.speaker == OWNER else m.member, m.text, m.job_id)
            for m in conversation.repo.active(member, limit)
        ]

    def _thread(self, job: Job) -> str:
        """The earlier conversation, for a job that began in it; empty for any other job."""
        conversation = self.wiring.conversation
        if conversation is None or job.parent:
            return ""
        try:
            origin = self._origin(job)
            thread = conversation.context(job.member, job.id, origin)
            if conversation.repo.for_job(origin or job.id) is None:
                return thread
            doing = doing_text(self.wiring.jobs.recent(30), job.member, job.id)
            return SEP.join(p for p in (thread, doing) if p)
        except Exception:  # the job still runs, just without the earlier thread
            log.warning("could not load the conversation for job %s", job.id, exc_info=True)
            return ""

    def _remember_owner(
        self, who: Member, project: str, text: str, origin: str, job_id: str
    ) -> None:
        if self.wiring.facts is not None:  # a Telegram voice note is his account, not this room
            here = spoken.get() and origin != "telegram"
            self.wiring.facts.from_talk(job_id, spoken_here=here)
        companion = self.wiring.companion
        if companion is not None and (who.key == ASSISTANT or "mona" in text.lower()):
            companion.heard(text, "mona")
        conversation = self.wiring.conversation
        if conversation is None:
            return
        channel = channel_of(origin, spoken=spoken.get())
        thread = thread_of.get() or who.key
        try:
            if project:
                label = self.wiring.workspace_name(project) if self.wiring.workspace_name else ""
                conversation.note_workspace(thread, project, label or project, channel)
            conversation.owner_said(thread, text, channel=channel, project=project, job_id=job_id)
        except Exception:  # a storage fault must not stop him being answered
            log.warning("could not store the owner's message", exc_info=True)

    def _style(self, agent: object, who: Member | None = None) -> None:
        """Short, conversational answers, in the member's own voice, for conversation jobs."""
        system = getattr(agent, "system", None)
        if not isinstance(system, str):
            return
        if CHAT_STYLE not in system:
            system += CHAT_STYLE
        if who is not None and MARK not in system:
            system += voice_of(who, system)
        companion = self.wiring.companion
        if companion is not None and who is not None and who.key == ASSISTANT:
            system = system.split(f"{SEP}{MARKER}")[0] + SEP + companion.manner()
        agent.system = system  # type: ignore[attr-defined]

    def _remember_cards(self, job: Job, requests: list[Request]) -> None:
        """Each approval the job is waiting on, as a card with buttons."""
        conversation = self.wiring.conversation
        if conversation is None or job.parent:
            return
        try:
            for request in requests:
                conversation.card(job.id, self._origin(job), card_payload(request))
        except Exception:
            log.warning("could not store the approval cards of job %s", job.id, exc_info=True)

    def _remember_reply(self, job: Job, text: str) -> None:
        companion = self.wiring.companion
        if companion is not None and job.member == ASSISTANT and not job.parent:
            companion.replied(text)
        conversation = self.wiring.conversation
        if conversation is None or job.parent:
            return
        try:
            if (said := conversation.replied(job.id, text, self._origin(job))) is not None:
                conversation.after_reply(said.member)
        except Exception:
            log.warning("could not store the reply to job %s", job.id, exc_info=True)

    @staticmethod
    def _plain_ask(request: Request) -> str:
        """One line to ask, then the action and the whole target, then the id."""
        brief = brief_of(request)
        if POST_MARK in str(getattr(request, "consequences", "")):  # the exact words, once
            return f"{brief.summary}\n(id {request.id})"
        action = getattr(request, "action", "")
        target = str(getattr(request, "target", ""))
        return f"{brief.summary}\n  {action}: {target} (id {request.id})"

    @staticmethod
    def _long_ask(request: Request) -> str:
        brief = brief_of(request)
        return f"{brief.summary}\n  Long command, approve it in the local app (id {request.id})"

    @staticmethod
    def _whole_command(request: Request) -> str:
        path = Path(tempfile.gettempdir()) / f"approval-{request.id}.txt"
        path.write_text(brief_of(request).details, encoding="utf-8")
        return str(path)

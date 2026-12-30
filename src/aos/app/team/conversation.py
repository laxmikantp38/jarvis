"""The owner's conversation: stored, fed back into every run, summarised as it grows.

One thread per member across channels and workspaces. The database is the memory,
so a restart loses nothing; an agent held in memory is never needed for the thread.
Messages are never deleted: a new conversation only marks the old ones archived.
"""

from __future__ import annotations

import contextvars
import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from aos.domain.team.conversation import (
    ASSISTANT,
    OWNER,
    Message,
    Summary,
    fit,
    overhead,
    redact_secrets,
    thread_text,
    tokens_of,
)
from aos.domain.team.members import ASSISTANT as COMPANION
from aos.domain.team.stories import in_short, is_story
from aos.ports.persistence.conversation import ConversationRepository

log = logging.getLogger(__name__)

REFRESH_EVERY = 20
SUMMARY_CHARS = 1200
TRANSCRIPT_CHARS = 12000
PAGE_MAX = 200
BACKOFF = timedelta(minutes=30)
PER_MESSAGE_CHARS = 2000
CHIEF = "chief"
TEAM = "team"
"""Every member's thread shown as one chat; never a thread of its own."""
LONG = 80
FRESH = timedelta(days=7)
"""How far back the companion's own talk is read; older things are in the summary and memory."""
SAME_MESSAGE = timedelta(seconds=5)

spoken: contextvars.ContextVar[bool] = contextvars.ContextVar("spoken", default=False)
"""True while a message that arrived as speech is being handled."""

owner_words: contextvars.ContextVar[str] = contextvars.ContextVar("owner_words", default="")
"""What he actually said, while a longer brief built from it is being handed to the team."""

thread_of: contextvars.ContextVar[str] = contextvars.ContextVar("thread_of", default="")
"""The member whose thread this message belongs to, when that is not who does the work.

Free text he did not address to anyone is the chief's conversation, whoever is chosen to do it."""


talking_to: contextvars.ContextVar[str] = contextvars.ContextVar("talking_to", default="")
"""The member the owner has picked in the chat, while his free text is being placed."""


Summarize = Callable[[str, str, str], str]
"""(thread member, summary so far, messages to fold in) -> the new summary; raises on failure."""
Visible = Callable[[str, str], bool]
"""(member doing the job, a message's workspace) -> whether that member may be shown it."""
Spawn = Callable[[Callable[[], None]], None]


def in_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="conversation-summary", daemon=True).start()


def _clean_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keys and tokens never go into a stored card, in a command or anywhere else."""
    if payload is None:
        return None
    return {
        k: redact_secrets(v)
        if isinstance(v, str)
        else [redact_secrets(i) if isinstance(i, str) else i for i in v]
        if isinstance(v, list)
        else v
        for k, v in payload.items()
    }


def _once(messages: list[Message]) -> list[Message]:
    """One message he sent to several people at once, or an idea kept in two threads: shown once."""
    kept: list[Message] = []
    for m in messages:
        same = (k for k in reversed(kept[-6:]) if k.speaker == m.speaker and k.text == m.text)
        twin = next(same, None)
        if (
            (m.speaker == OWNER or len(m.text) > LONG)
            and twin is not None
            and twin.member != m.member
            and abs(m.at - twin.at) <= SAME_MESSAGE
        ):
            continue
        kept.append(m)
    return kept


@dataclass
class Conversation:
    repo: ConversationRepository
    now: Callable[[], datetime]
    summarize: Summarize | None = None
    max_messages: int = 30
    max_tokens: int = 6000
    names: Callable[[], dict[str, str]] = lambda: {}
    visible: Visible = lambda member, project: True
    spawn: Spawn = in_thread
    _locks: dict[str, threading.Lock] = field(default_factory=dict, init=False)
    _guard: threading.Lock = field(default_factory=threading.Lock, init=False)
    _busy: set[str] = field(default_factory=set, init=False)
    _failed: dict[str, datetime] = field(default_factory=dict, init=False)

    def _lock_of(self, member: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(member, threading.Lock())

    # --- writing -----------------------------------------------------------

    def say(  # noqa: PLR0913 - one message's facts, all keyword-only
        self,
        member: str,
        speaker: str,
        text: str,
        *,
        channel: str = "local-ui",
        project: str = "",
        job_id: str = "",
        kind: str = "text",
        payload: dict[str, Any] | None = None,
    ) -> Message:
        clean = redact_secrets(text)
        found = _clean_payload(payload)
        return self.repo.add(
            Message(
                member,
                speaker,
                clean,
                self.now(),
                channel,
                project,
                job_id,
                kind=kind,
                payload=found,
            )
        )

    def owner_said(self, member: str, text: str, **where: Any) -> Message:
        return self.say(member, OWNER, text, **where)

    def assistant_said(self, member: str, text: str, **where: Any) -> Message:
        return self.say(member, ASSISTANT, text, **where)

    def card(self, job_id: str, origin: str, payload: dict[str, Any]) -> Message | None:
        """An approval as a card in the thread of the job that is waiting on it."""
        asked = self.repo.for_job(origin or job_id)
        if asked is None:
            return None
        return self.say(
            asked.member,
            ASSISTANT,
            str(payload.get("summary", "")),
            channel=asked.channel,
            project=asked.project,
            job_id=job_id,
            kind="approval",
            payload=payload,
        )

    def which_one(self, member: str, payloads: list[dict[str, Any]], channel: str) -> None:
        """Several approvals are open and he said "yes": ask which, with a card for each."""
        try:
            self.assistant_said(member, "Which one?", channel=channel)
            for payload in payloads:
                self.assistant_said(
                    member,
                    str(payload.get("summary", "")),
                    channel=channel,
                    kind="approval",
                    payload=payload,
                )
        except Exception:
            log.warning("could not store the approval cards", exc_info=True)

    def suggested(self, member: str, text: str, line: str, items: list[str], channel: str) -> None:
        """What he said that we could not place, and chips to tap instead."""
        self.asked(member, text, line, channel, items)

    def note_workspace(self, member: str, project: str, label: str, channel: str) -> None:
        """A small note when the owner moves to another workspace; the thread carries on."""
        last = self.repo.last(member)
        if project and last is not None and last.project != project:
            self.say(
                member,
                ASSISTANT,
                f"Workspace: {label or project}",
                channel=channel,
                project=project,
            )

    def asked(
        self, member: str, text: str, question: str, channel: str, items: list[str] | None = None
    ) -> None:
        """His request, and the question we put back to him instead of running it yet."""
        try:
            if text:
                self.owner_said(member, text, channel=channel)
            if items:
                self.assistant_said(
                    member, question, channel=channel, kind="suggestions", payload={"items": items}
                )
            else:
                self.assistant_said(member, question, channel=channel)
        except Exception:  # the question is still asked
            log.warning("could not store the question", exc_info=True)

    def replied(self, job_id: str, text: str, origin: str = "") -> Message | None:
        """The assistant's answer to a job that began in the conversation.

        `origin` is the first job of a chain of retries, which is the one he spoke to.
        """
        asked = self.repo.for_job(origin or job_id)
        if asked is None:
            return None
        return self.say(
            asked.member,
            ASSISTANT,
            text,
            channel=asked.channel,
            project=asked.project,
            job_id=job_id,
        )

    def new_conversation(self, member: str) -> int:
        """Archive the thread; the next message starts a fresh context."""
        with self._lock_of(member):
            top = self.repo.top_id(member)
            archived = self.repo.archive(member)
            self.repo.set_summary(Summary(member, "", top))
        return archived

    # --- reading -----------------------------------------------------------

    def history(
        self, member: str, before: int | None = None, limit: int = 50
    ) -> tuple[list[Message], bool, int]:
        """(messages oldest first, whether older exist, the cursor for the next `before`)."""
        found, more = self.repo.page(member, before, max(1, min(limit, PAGE_MAX)))
        cursor = found[0].id if found else (before or self.repo.top_id(member) + 1)
        return found, more, cursor

    def team_history(
        self, members: Sequence[str], before: int | None = None, limit: int = 50
    ) -> tuple[list[Message], bool, int]:
        """Every member's thread as one chat, by time, paged by message id like one thread."""
        size = max(1, min(limit, PAGE_MAX))
        found: list[Message] = []
        more = False
        for member in members:
            page, older = self.repo.page(member, before, size)
            found.extend(page)
            more = more or older
        found.sort(key=lambda m: m.id)
        if len(found) > size:
            found, more = found[-size:], True
        top = max((self.repo.top_id(m) for m in members), default=0)
        cursor = found[0].id if found else (before or top + 1)
        return _once(found), more, cursor

    def context(self, job_member: str, job_id: str, origin: str = "") -> str:
        """The thread to put before a job's request, or empty when the job is not a conversation.

        The chief sees the whole thread and its summary. Anyone else sees only the messages
        about their own workspaces: personal and business talk never cross, and untagged lines
        and the summary (which mixes them) stay with the chief.
        """
        asked = self.repo.for_job(origin or job_id)
        if asked is None:
            return ""
        thread = asked.member  # not always the member doing the job
        window = self.repo.active(thread, self.max_messages + 2)
        mine = {job_id, origin} - {""}
        earlier = [m for m in window if m.id < asked.id and m.job_id not in mine]
        earlier = [replace(m, text=in_short(m.text)) if is_story(m.text) else m for m in earlier]
        if thread == COMPANION:
            earlier = [m for m in earlier if self.now() - m.at <= FRESH]
        summary = ""
        if job_member in {CHIEF, thread}:  # the chief's own, or a member's own thread
            summary = self.repo.summary(thread).text[:SUMMARY_CHARS]
            if job_member != CHIEF:
                earlier = [
                    m for m in earlier if not m.project or self.visible(job_member, m.project)
                ]
        else:
            earlier = [m for m in earlier if m.project and self.visible(job_member, m.project)]
        room = self.max_tokens - overhead() - (tokens_of(summary) + 2 if summary else 0)
        if room <= 0:
            return ""
        return thread_text(summary, fit(earlier, self.names(), self.max_messages, room))

    # --- the rolling summary -------------------------------------------------

    def after_reply(self, member: str) -> None:
        """Refresh the summary in the background when enough has been dropped from the window."""
        if self.summarize is not None:
            self.spawn(lambda: self._refresh_quietly(member))

    def _refresh_quietly(self, member: str) -> None:
        self.refresh(member)

    def refresh(self, member: str) -> bool:
        """Fold what fell out of the window into the summary; False when it did not run."""
        if self.summarize is None:
            return False
        with self._guard:
            failed = self._failed.get(member)
            if member in self._busy or (failed and self.now() - failed < BACKOFF):
                return False
            self._busy.add(member)
        try:
            return self._fold(member, self.summarize)
        finally:
            with self._guard:
                self._busy.discard(member)

    def _fold(self, member: str, summarize: Summarize) -> bool:
        stored = self.repo.summary(member)
        pending = self.repo.between(member, stored.upto_id, 1000)
        dropped = pending[: -self.max_messages] if self.max_messages > 0 else pending
        if len(dropped) < REFRESH_EVERY:
            return False
        taken: list[Message] = []
        lines: list[str] = []
        size = 0
        for m in dropped:  # oldest first; what does not fit waits for the next refresh
            line = f"{'Owner' if m.speaker == OWNER else 'Assistant'}: {m.text[:PER_MESSAGE_CHARS]}"
            if taken and size + len(line) > TRANSCRIPT_CHARS:
                break
            taken.append(m)
            lines.append(line)
            size += len(line) + 1
        try:
            text = summarize(member, stored.text, "\n".join(lines))
        except Exception:  # the old summary stays, and the model is left alone for a while
            log.warning("conversation summary failed for %s", member, exc_info=True)
            with self._guard:
                self._failed[member] = self.now()
            return False
        text = redact_secrets(text.strip())[:SUMMARY_CHARS]
        with self._lock_of(member):  # never over a new conversation that began meanwhile
            unchanged = self.repo.summary(member).upto_id == stored.upto_id
            alive = self.repo.between(member, taken[-1].id - 1, 1)
            if not text or not unchanged or not alive or alive[0].id != taken[-1].id:
                return False
            self.repo.set_summary(Summary(member, text, taken[-1].id))
        return True

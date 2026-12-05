"""Turning free text into a job: which workspace, who, and what to say when it is unclear."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from aos.app.intake import suggest
from aos.app.intake.activity import command_received
from aos.app.intake.workspaces import read as read_workspace
from aos.app.team.conversation import owner_words, spoken, talking_to, thread_of
from aos.app.team.team import Team, TeamError
from aos.domain.team.conversation import channel_of
from aos.domain.team.members import ANY

log = logging.getLogger(__name__)

# Long enough for a question with a tool call or two; past this, report later.
QUICK_ANSWER_SECONDS = 75
_READ_ONLY = (
    "Across every workspace, read-only: look and report, change nothing, send nothing, "
    "publish nothing, and keep each workspace's facts separate.\n"
)


class Routing:
    """What `Intake` needs to place free text; its own fields are used as they are."""

    team: Team | None
    projects: Any
    pending: dict[str, tuple[datetime, str, str]]

    def now(self) -> datetime:  # pragma: no cover - replaced by the dataclass field
        raise NotImplementedError

    def _route(self, member: str, text: str, channel: str, *, said: str = "") -> str:
        """Read the workspace from the words; ask when it is unclear, else run the job."""
        seen = read_workspace(text, self.projects.all())
        if seen.ask and (only := self._sole_workspace(member)):
            # Asking a person who works in one workspace already says which.
            return self._through_team(member, text, channel, only, said=said)
        if seen.ask:
            self.pending[channel] = (self.now(), member, text)
            self._remember_question(member or "chief", text, seen.ask, channel, said)
            return seen.ask
        if seen.everything:
            return self._through_team(
                member or "chief",
                _READ_ONLY + text,
                channel,
                read_only=True,
                said=said or text,
                thread="" if member else "chief",
            )
        return self._through_team(
            member or seen.member,
            text,
            channel,
            seen.workspace,
            said=said,
            thread="" if member else "chief",
        )

    def _remember_question(
        self, member: str, text: str, question: str, channel: str, said: str = ""
    ) -> None:
        """His request and our "Which workspace?" belong in the thread too."""
        conversation = getattr(getattr(self.team, "wiring", None), "conversation", None)
        if conversation is not None:
            chips = suggest.workspace_names(self.projects.all())
            where = channel_of(channel, spoken=spoken.get())
            conversation.asked(member, said or text, question, where, chips)

    def _through_team(  # noqa: PLR0913 - the optional fields of one conversation turn
        self,
        member: str,
        text: str,
        channel: str,
        project: str = "",
        *,
        read_only: bool = False,
        said: str = "",
        thread: str = "",
    ) -> str:
        """Answer in the same breath when the job is quick, otherwise later.

        Most messages are a question with a quick answer; making him wait for a
        second message for those would be absurd. Long work replies "on it"
        now and reports on the same channel when it lands.
        """
        assert self.team is not None  # noqa: S101 - checked by the caller
        try:
            words, whose = owner_words.set(said), thread_of.set(thread)
            try:
                job = self.team.talk(
                    member, text, origin=channel, project=project, read_only=read_only
                )
            finally:
                owner_words.reset(words)
                thread_of.reset(whose)
        except TeamError as unknown:
            return self._refused(str(unknown), channel)
        command_received(self.team, job, channel, said or text)
        label = self.team.label(job.project)
        done = self.team.wait([job.id], timeout=QUICK_ANSWER_SECONDS)
        if done and not done[0].status.is_open:
            self.team.reported(job.id)
            return self._named(member, channel, thread, label + done[0].result)
        who = self.team.member(member)
        name = who.name if who else member
        if done and done[0].approvals:
            return label + done[0].result + "\nReply 'approve' or 'deny'."
        if channel == "telegram":
            return f"{label}{name} is on it. I'll message you when it is done."
        return f"{label}On it — I'll get back to you."

    def _named(self, member: str, channel: str, thread: str, text: str) -> str:
        """On Telegram a reply from someone the owner addressed starts with who it is from."""
        if channel != "telegram" or thread:
            return text
        who = self.team.member(member) if self.team is not None else None
        if who is None or who.key == "chief":
            return text
        return text if text.startswith(f"{who.name}:") else f"{who.name}: {text}"

    def _note_sent(self, who: str, channel: str) -> None:
        """`@name ...` from the chief's thread: say in that thread where the words went."""
        conversation = getattr(getattr(self.team, "wiring", None), "conversation", None)
        finder = getattr(self.team, "member", None)
        member = finder(who) if finder is not None else None
        if conversation is None or member is None or member.key == "chief" or talking_to.get():
            return
        try:
            where = channel_of(channel, spoken=spoken.get())
            conversation.assistant_said("chief", f"Sent to {member.name}", channel=where)
        except Exception:  # the message still goes
            log.warning("could not store the note", exc_info=True)

    def _suggest(self, raw: str, found: suggest.Suggestion, channel: str) -> str:
        """Say it kindly with options; the chat also gets them as chips to tap."""
        conversation = getattr(getattr(self.team, "wiring", None), "conversation", None)
        if conversation is not None:
            where = channel_of(channel, spoken=spoken.get())
            who = talking_to.get() or "chief"
            conversation.suggested(who, raw, found.line, list(found.items), where)
        return found.as_text()

    def _refused(self, problem: str, channel: str) -> str:
        """A person or workspace that does not exist: the reason, and who or where does."""
        names = [m.key for m in self.team.members] if self.team is not None else []
        items = [f"@{n} what are you working on?" for n in names[:3]]
        if "nobody called" not in problem:
            items = suggest.workspace_names(self.projects.all())
        return self._suggest("", suggest.Suggestion(problem + " Try:", tuple(items[:3])), channel)

    def _sole_workspace(self, member: str) -> str:
        who = self.team.member(member) if member and self.team is not None else None
        spaces = who.workspaces if who is not None else ()
        return spaces[0] if len(spaces) == 1 and spaces[0] != ANY else ""

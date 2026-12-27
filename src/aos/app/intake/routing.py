"""Turning free text into a job: which workspace, who, and what to say when it is unclear."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from aos.app.intake import suggest
from aos.app.intake.activity import command_received
from aos.app.intake.addressing import addressed, replied_to
from aos.app.intake.workspaces import read as read_workspace
from aos.app.system.power import OFF_LINE
from aos.app.system.talking import says_bye
from aos.app.team.conversation import CHIEF, TEAM, owner_words, spoken, talking_to, thread_of
from aos.app.team.team import Team, TeamError
from aos.domain.team.conversation import channel_of
from aos.domain.team.members import ANY
from aos.ports.channel import InboundMessage

log = logging.getLogger(__name__)

NAMING_CHANNELS = ("telegram", "cli")
"""Channels with no member picker: a name at the start of the words says who they are for."""
# Long enough for a question with a tool call or two; past this, report later.
QUICK_ANSWER_SECONDS = 75
NOT_HIS_WORDS = "I do not act on forwarded messages. Write or say it yourself."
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

    def _switched_off(self) -> bool:  # pragma: no cover - defined by `Intake`
        raise NotImplementedError

    def _not_his_words(self, message: InboundMessage, reply: Any) -> bool:
        """A forwarded (or group) message, typed or spoken: somebody else's words. They decide
        nothing, order nothing and answer no waiting question; he says it himself instead."""
        if not message.secondhand:
            return False
        stopped = self.waking.acknowledge()  # type: ignore[attr-defined]  # as any message does
        for line in (stopped, NOT_HIS_WORDS):
            if line:
                reply(line)
        return True

    def _computed(self, message: InboundMessage, reply: Any) -> bool:
        """A short computer command: done here, before any model. A waiting question or
        request for changes gets the words first."""
        if self._team_held(message, reply):
            return True
        commands = getattr(self, "computer", None)  # a partly built Intake (tests) has none
        waiting = message.channel in self.pending or message.channel in getattr(self, "changes", {})
        if commands is None or waiting or talking_to.get():
            return False
        said = commands.take(message)
        if said is None:
            return False
        stopped = self.waking.acknowledge()  # type: ignore[attr-defined]  # as any message does
        for line in (stopped, said):
            if line:
                reply(line)
        return True

    def _team_held(self, message: InboundMessage, reply: Any) -> bool:
        """ "pause team" and "resume team"; a goodbye also ends the discussion, and is answered."""
        talking = getattr(self, "talking", None)
        if talking is None or message.secondhand:
            return False
        said = str(talking.command(message.text, message.channel))
        if said:
            reply(said)
        elif says_bye(message.text):
            talking.over("he said bye")
        return bool(said)

    def _thread_of(self, message: InboundMessage) -> str:
        """Whose thread free text goes to: the open one, or on Telegram the member being replied to."""
        if message.member:
            return "" if message.member in (CHIEF, TEAM) else message.member
        if message.channel == "telegram" and message.reply_to_text and self.team is not None:
            return replied_to(message.reply_to_text, self.team.members)
        return ""

    def _names_someone(self, text: str, channel: str, *, team: bool) -> bool:
        """The team chat, Telegram and the terminal: words that start with a member's name go to
        them alone.

        A name later in the sentence changes nothing, and the chief named alone means what no
        name means. `@name` on Telegram and the terminal keeps its own path.
        """
        if self.team is None or not (team or channel in NAMING_CHANNELS):
            return False
        if not team and text.startswith("@"):
            return False
        found = addressed(text, self.team.members)
        return found is not None and found[0] != [CHIEF]

    def _to_named(self, raw: str, channel: str, *, team: bool) -> str:
        """Each member named at the start gets the words without their name, in their thread."""
        assert self.team is not None  # noqa: S101 - checked by `_names_someone`
        found = addressed(raw, self.team.members)
        if found is None:
            return ""
        if self._switched_off():
            return OFF_LINE
        keys, rest = found
        answers = []
        for i, key in enumerate(keys):
            if key != CHIEF and not team:
                self._note_sent(key, channel)
            who = "" if key == CHIEF else key
            # In the team chat his own words, name and all, show who he spoke to.
            said = raw if team else ""
            answers.append(self._route(who, rest, channel, said=said, wait=i == len(keys) - 1))
        return "\n".join(a for a in answers if a)

    def _route(
        self, member: str, text: str, channel: str, *, said: str = "", wait: bool = True
    ) -> str:
        """Read the workspace from the words; ask when it is unclear, else run the job."""
        seen = read_workspace(text, self.projects.all())
        if seen.ask and (only := self._sole_workspace(member)):
            # Asking a person who works in one workspace already says which.
            return self._through_team(member, text, channel, only, said=said, wait=wait)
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
                wait=wait,
            )
        return self._through_team(
            member or self._on_duty(seen.member),
            text,
            channel,
            seen.workspace,
            said=said,
            thread="" if member else "chief",
            wait=wait,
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
        wait: bool = True,
    ) -> str:
        """Answer in the same breath when the job is quick, otherwise later.

        Most messages are a question with a quick answer; making him wait for a
        second message for those would be absurd. Long work replies "on it"
        now and reports on the same channel when it lands.
        """
        assert self.team is not None  # noqa: S101 - checked by the caller
        talking = getattr(self, "talking", None)
        if talking is not None and not says_bye(said or text):
            talking.heard("a message to the team")  # before the job exists: it is part of the talk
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
        # Several people asked at once: only the last is waited for, the rest work alongside.
        done = self.team.wait([job.id], timeout=QUICK_ANSWER_SECONDS) if wait else []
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
        """On Telegram (and the terminal) a reply from someone the owner addressed starts with
        who it is from."""
        if channel not in NAMING_CHANNELS or thread:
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
        if "switched off" in problem:  # the refusal already names who else can do it
            return problem
        names = [m.key for m in self.team.members] if self.team is not None else []
        items = [f"@{n} what are you working on?" for n in names[:3]]
        if "nobody called" not in problem:
            items = suggest.workspace_names(self.projects.all())
        return self._suggest("", suggest.Suggestion(problem + " Try:", tuple(items[:3])), channel)

    def _on_duty(self, member: str) -> str:
        """The member the words point to, or the chief when that member is switched off."""
        enabled = getattr(self.team, "enabled", None)
        if member and enabled is not None and not enabled(member):
            return "chief"
        return member

    def _sole_workspace(self, member: str) -> str:
        who = self.team.member(member) if member and self.team is not None else None
        spaces = who.workspaces if who is not None else ()
        return spaces[0] if len(spaces) == 1 and spaces[0] != ANY else ""

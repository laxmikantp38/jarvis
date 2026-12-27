"""Where every inbound message lands, whatever channel carried it.

One path in, so a capability added here works from Telegram, WhatsApp and the
phone relay without being wired three times (AD-6). Real command handling
grows here; today it answers the two questions worth answering and is honest
about the rest.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aos.app.agent.loop import Agent
from aos.app.computer.commands import ComputerCommands
from aos.app.intake import bare_decision as bare
from aos.app.intake import slash, suggest
from aos.app.intake.commute_commands import CommuteCommands
from aos.app.intake.content_commands import ContentCommands
from aos.app.intake.deciding_commands import DecidingCommands
from aos.app.intake.execution_commands import ExecutionCommands
from aos.app.intake.feedback_commands import FeedbackCommands
from aos.app.intake.footage_commands import footage_reply
from aos.app.intake.judgement_commands import JudgementCommands
from aos.app.intake.model_command import ModelCommand
from aos.app.intake.money_commands import MoneyCommands
from aos.app.intake.post_commands import PostCommands, answer, is_post_command
from aos.app.intake.routing import Routing
from aos.app.intake.task_commands import complete_reply, open_tasks_reply
from aos.app.intake.team_views import jobs_list, next_up, team_status
from aos.app.intake.workspaces import read as read_workspace
from aos.app.meeting.meeting import (
    MeetingError,
    Meetings,
    words_end_meeting,
    words_say_meeting,
)
from aos.app.review.weekly import WeeklyReview
from aos.app.scheduling.waking import Waking
from aos.app.system.actions import SystemActions
from aos.app.system.power import OFF_LINE
from aos.app.system.talking import Talking
from aos.app.team.conversation import TEAM, spoken, talking_to
from aos.app.team.team import Team, TeamError
from aos.app.work.capture import TaskCapture
from aos.domain.team.members import Member
from aos.ports.channel import InboundMessage
from aos.ports.persistence.content import FootageRepository
from aos.ports.persistence.triggers import TriggerRepository
from aos.ports.persistence.work import ProjectRepository, TaskRepository

log = logging.getLogger(__name__)

PENDING_FOR = timedelta(minutes=10)

Reply = Callable[[str], None]
Matcher = Callable[[str], bool]
Responder = Callable[[str], str]


def _exactly(*words: str) -> Matcher:
    options = set(words)
    return lambda text: text in options


def _starting(*prefixes: str) -> Matcher:
    """A verb followed by something, so "task" alone does not match "tasks"."""
    return lambda text: any(text == prefix or text.startswith(prefix + " ") for prefix in prefixes)


def _with_id(verb: str) -> Matcher:
    def matches(text: str) -> bool:
        parts = text.split()
        return (
            len(parts) > 1
            and parts[0] == verb
            and parts[1][:1].isalnum()
            and any(ch.isdigit() for ch in parts[1])
        )

    return matches


def _job_command(verb: str) -> Matcher:
    """`pause 1a2b3c4d` only: any other sentence starting with the word is for the chief."""

    def matches(text: str) -> bool:
        verb_word, _, rest = text.partition(" ")
        return verb_word == verb and re.fullmatch(r"[0-9a-f]{8}", rest) is not None

    return matches


_JOB_VERBS = {"pause": "pause", "resume": "resume", "stop": "cancel"}


def _after(verb: str, raw: str) -> str:
    return raw[len(verb) :].strip()


@dataclass(frozen=True, slots=True)
class Intake(Routing):
    triggers: TriggerRepository
    footage: FootageRepository
    projects: ProjectRepository
    tasks: TaskRepository
    capture: TaskCapture
    money: MoneyCommands
    deciding: DecidingCommands
    execution: ExecutionCommands
    commute: CommuteCommands
    judgement: JudgementCommands
    reels: ContentCommands
    review: WeeklyReview
    waking: Waking
    agent: Agent | None
    zone: ZoneInfo
    agent_name: str
    horizon_days: int
    now: Callable[[], datetime]
    team: Team | None = None
    reload: Callable[[], str] | None = None
    pending: dict[str, tuple[datetime, str, str]] = field(default_factory=dict)
    """channel -> (when, member or empty, request) that is waiting on a workspace answer."""
    videos: Callable[[], str] | None = None
    system: SystemActions | None = None  # without it /pause, /resume, /stop act on jobs only
    meetings: Meetings | None = None
    talking: Talking | None = None
    models: ModelCommand | None = None
    feedback: FeedbackCommands | None = None
    posts: PostCommands | None = None  # a post card's buttons: post <id> <verb>, slot <id> ..
    computer: ComputerCommands | None = None  # "open chrome", "pause": no model needed
    changes: dict[str, tuple[datetime, str]] = field(default_factory=dict)
    """channel -> (when, approval id) that is waiting on one line of feedback.

    Kept like `pending`, for the same ten minutes, but separate: neither answers the other."""

    def handle(self, message: InboundMessage, reply: Reply) -> None:
        """One inbound message; remembers whether it was spoken for the stored conversation."""
        token = spoken.set(message.voice)
        picked = talking_to.set(self._thread_of(message))
        try:
            taken = self._not_his_words(message, reply) or self._rated(message, reply)
            if not (taken or self._computed(message, reply)):
                self._handle(message, reply)
        finally:
            talking_to.reset(picked)
            spoken.reset(token)

    def _rated(self, message: InboundMessage, reply: Reply) -> bool:
        """A rating of a reply, or the reason after a poor mark: answered here, nothing else."""
        rating = getattr(self, "feedback", None)  # a partly built Intake (tests) has none
        said = rating.take(message) if rating is not None else None
        if said is None:
            return False
        stopped = self.waking.acknowledge()  # any message stops the alarm, this one too
        for line in (stopped, said):
            if line:
                reply(line)
        return True

    def _handle(self, message: InboundMessage, reply: Reply) -> None:
        """Dispatch, not a ladder.

        An if/elif chain grows a branch per capability and eventually becomes
        the thing nobody wants to touch. A table adds a row instead.
        """
        raw = message.text.strip()
        text = raw.lower()

        # Any message at all stops the alarm. Making him find a particular
        # word at 06:00 would be absurd, and the reply still goes out below.
        stopped = self.waking.acknowledge()
        if stopped is not None:
            reply(stopped)
        log.info("inbound from %s: %s", message.channel, text[:80])

        command = slash.parse(raw)
        if command is not None:
            said = self._slash(*command)
            if said.startswith(slash.UNKNOWN):
                said = self._suggest(
                    raw, suggest.unknown_command(said, self.projects.all()), message.channel
                )
            reply(said)
            return
        decision = slash.decision(raw)  # lower-cased inside, except a note keeps its words
        if decision:
            raw = text = decision  # "No." is the word "no"
            if decision.startswith("changes ") and ":" not in decision:
                pass  # asks again, which replaces the earlier request
            else:
                self.changes.pop(message.channel, None)  # a decision; the note is dropped
        elif feedback := self._take_feedback(message.channel):
            reply(slash.send_changes(self.execution, self.team, feedback, raw, message.channel))
            return

        for matches, respond in self._commands(message.channel, team=message.member == TEAM):
            if matches(text):
                reply(respond(raw))
                return

        waiting = message.channel in self.pending  # the next words may answer a question
        unclear = None if waiting else suggest.check(raw, self.projects.all())
        if unclear is not None:
            reply(self._suggest(raw, unclear, message.channel))
            return

        # Not a known command, so it is a job rather than a lookup. The team
        # does it; only if there is neither team nor agent does the apology apply.
        reply(self._delegate(raw, message.channel))

    def _commands(self, channel: str, *, team: bool = False) -> list[tuple[Matcher, Responder]]:
        """Order matters only where prefixes could overlap.

        The channel is closed over rather than stored, because an approval's
        legitimacy depends on where the message came from and the router holds
        no per-message state.
        """
        return [
            # "Meera, ..." in the team chat or on Telegram: hers alone, whatever the words.
            (
                lambda text: self._names_someone(text, channel, team=team),
                lambda raw: self._to_named(raw, channel, team=team),
            ),
            (_exactly("next", "what's next", "whats next"), lambda _: self._next_up()),
            (_starting("now", "what now", "what should i do"), self.deciding.what_now),
            (_exactly("plan", "today", "schedule"), self.deciding.plan),
            (_exactly("replan", "rest of the day"), self.deciding.replan),
            (_starting("why"), self._why),
            (_exactly("stop", "drop", "cut"), self.deciding.stop),
            (_exactly("status", "how are you"), lambda _: self._status()),
            (words_end_meeting, lambda _: self._meeting_end()),
            (lambda text: words_say_meeting(text) is not None, self._meeting_call),
            (_starting("earned", "earn", "received", "got paid"), self.money.earned),
            (_starting("spent", "paid", "bought"), self.money.spent),
            (_exactly("money", "net", "position"), lambda _: self.money.position()),
            (_exactly("goal", "goals", "target", "trajectory"), lambda _: self.money.standing()),
            (_starting("task"), lambda raw: self._capture(_after("task", raw))),
            (_exactly("tasks", "todo"), lambda _: self._tasks()),
            (_starting("done"), lambda raw: self._complete(_after("done", raw))),
            (_exactly("projects"), lambda _: self._projects()),
            (
                _starting("footage"),
                lambda raw: footage_reply(
                    self.footage, raw.lower(), self.now(), self.zone, self.horizon_days
                ),
            ),
            (_starting("idea", "reel"), self.reels.idea),
            (_exactly("ideas", "reels"), self.reels.ideas),
            # Bare "schedule" is the day plan, matched above. With an argument
            # it is a publish date.
            (_starting("schedule"), self.reels.schedule),
            (_exactly("calendar", "content"), self.reels.calendar),
            (_exactly("supply", "footage gap"), self.reels.supply),
            # Only with an item id; "write a caption for..." is a job for the team.
            (_with_id("write"), self.reels.write),
            (_starting("bundle", "publish"), self.reels.bundle),
            (_starting("measured", "measure"), self.reels.measured),
            (_exactly("patterns", "what works"), self.reels.patterns),
            (_starting("decide", "decided", "decision"), self.judgement.decide),
            (_exactly("decisions"), self.judgement.decisions_list),
            (_starting("experiment", "try"), self.judgement.experiment),
            (_exactly("experiments"), self.judgement.experiments_list),
            (_starting("conclude"), self.judgement.conclude),
            (_exactly("review", "weekly", "weekly review"), self._review),
            (_starting("brief", "briefing"), self.commute.brief),
            (_starting("mode"), self.commute.mode),
            (_exactly("shape", "day shape"), self.commute.today_shape),
            (_exactly("tools", "what can you do"), self.execution.tools),
            (_exactly("waiting", "pending", "approvals"), self.execution.waiting),
            (is_post_command, lambda raw: answer(self, raw, channel)),
            (_starting("approve", "yes"), lambda raw: self._decide(raw, channel, granted=True)),
            (
                _starting("deny", "refuse", "no"),
                lambda raw: self._decide(raw, channel, granted=False),
            ),
            (
                lambda text: slash.CHANGES_NOTE.fullmatch(text) is not None,
                lambda raw: slash.changes_with_note(self.execution, self.team, raw, channel),
            ),
            (_job_command("changes"), lambda raw: self._ask_for_changes(raw, channel)),
            (_exactly("team", "who is working", "floor"), lambda _: self._team_status()),
            (_exactly("jobs", "board"), lambda _: self._jobs()),
            (_job_command("pause"), lambda raw: self._control("pause", _after("pause", raw))),
            (_job_command("resume"), lambda raw: self._control("resume", _after("resume", raw))),
            (_job_command("cancel"), lambda raw: self._control("cancel", _after("cancel", raw))),
            (_job_command("retry"), lambda raw: self._control("retry", _after("retry", raw))),
            (
                _exactly("reload", "reconnect"),
                lambda _: self.reload() if self.reload else "Nothing to reload.",
            ),
            (_starting("ask"), lambda raw: self._ask_member(_after("ask", raw), channel)),
            (lambda text: text.startswith("@"), lambda raw: self._ask_member(raw[1:], channel)),
            (_exactly("history", "what did you do"), self.execution.history),
            (_starting("why did you"), self.execution.why_did_you),
            (_starting("permission"), self.execution.permission),
            (_exactly("help", "?"), lambda _: self._help()),
        ]

    def _switched_off(self) -> bool:
        """Off or on its way off: no new model work for direct chat; commands still answer."""
        system = getattr(self, "system", None)  # a partly built Intake (tests) has none
        return system is not None and system.state.paused

    def _delegate(self, raw: str, channel: str = "cli") -> str:
        if self._switched_off():
            return OFF_LINE
        if self.team is not None:
            waiting = self.pending.pop(channel, None)
            if waiting is not None and self.now() - waiting[0] <= PENDING_FOR:
                answer = read_workspace(raw, self.projects.all())
                if answer.workspace:  # a reply naming one workspace finishes the earlier request
                    return self._route(waiting[1], f"{waiting[2]} for {raw}", channel, said=raw)
            return self._route(talking_to.get(), raw, channel)
        if self.agent is None:
            return (
                "No model is configured, so I can only do the commands I know. "
                "Run: python run.py --set-secret anthropic_api_key"
            )
        try:
            outcome = self.agent.handle(raw)
        except Exception as failure:
            # A model or network failure must not look like a refusal to work.
            log.exception("agent failed on: %s", raw[:80])
            return f"I could not finish that: {failure}"
        log.info("agent used %s steps on: %s", outcome.steps, raw[:60])
        return outcome.describe()

    def _ask_member(self, rest: str, channel: str) -> str:
        """`ask meera plan next week` or `@ananya check bazaar` - straight to one person."""
        if self.team is None:
            return "The team is not running."
        if self._switched_off():
            return OFF_LINE
        who, _, text = rest.strip().partition(" ")
        if not text.strip():
            return "Say who and what: 'ask meera plan this week for ghumr'."
        self._note_sent(who, channel)
        return self._route(who, text, channel)

    def _decide(self, raw: str, channel: str, *, granted: bool) -> str:
        if (
            " " not in raw.strip()
        ):  # a bare yes or no: which approval is clear from how many are open
            conversation = getattr(getattr(self.team, "wiring", None), "conversation", None)
            said, only = bare.resolve(
                self.execution, conversation, self.now(), channel, granted=granted
            )
            if not only:
                return said
            verb = "approve" if granted else "deny"
            answer = self._decide(f"{verb} {only}", channel, granted=granted)
            return answer.splitlines()[0]
        answer = (
            self.execution.approve(raw, channel) if granted else self.execution.deny(raw, channel)
        )
        reference = raw.split(maxsplit=1)[-1].strip() if " " in raw.strip() else ""
        if reference and self.team is not None and self.team.decided(reference, granted=granted):
            answer += "\nCarrying on with the job."
        return answer

    def _slash(self, name: str, rest: str = "") -> str:
        if rest and name in _JOB_VERBS:
            return self._control(_JOB_VERBS[name], rest)
        reads: dict[str, Callable[[], str]] = {
            "status": self._status,
            "projects": self._projects,
            "team": self._team_status,
            "tasks": self._tasks,
            "approvals": self.execution.waiting,
            "reports": lambda: self._review(""),
            "videos": lambda: self.videos() if self.videos else "Videos are not set up.",
            "alarms": lambda: slash.alarms(self.triggers, self.zone),
        }
        if name == "model":
            return self.models.run(rest) if self.models else "Model switching is not set up."
        if name == "meeting":
            return (
                self._meeting_end()
                if rest.lower() in {"end", "stop", "over"}
                else self._meeting_call(rest)
            )
        if name in slash.EVERYTHING:
            return slash.everything(self.system, self.team, name)
        if name in slash.WORKSPACE_COMMANDS:
            return slash.workspace_summary(self.projects.all(), self.team, name)
        return slash.answer(name, reads)

    def _ask_for_changes(self, raw: str, channel: str) -> str:
        reference = _after("changes", raw).strip()
        if self.team is None or self.team.job_waiting_on(reference) is None:
            return "Nothing is waiting on that."
        earlier = self.changes.get(channel)
        self.changes[channel] = (self.now(), reference)
        replaced = "Replacing your earlier request for changes. " if earlier else ""
        return f"{replaced}What should change? Reply with one line. I will wait 10 minutes."

    def _take_feedback(self, channel: str) -> str:
        """The approval id this channel's next line is feedback for, taken in one step.

        Popped at once so two racing notes cannot both act; empty once it has lapsed.
        """
        waiting = self.changes.pop(channel, None)
        if waiting is None or self.now() - waiting[0] > PENDING_FOR:
            return ""
        return waiting[1]

    def _team_status(self) -> str:
        return team_status(self.team)

    def _jobs(self) -> str:
        return jobs_list(self.team)

    def _control(self, verb: str, reference: str) -> str:
        """`pause <id>`, `resume <id>`, `cancel <id>`, `retry <id>` on a team job."""
        if self.team is None:
            return "The team is not running."
        if not reference.strip():
            return f"Say which job: '{verb} <id>' (ids are in 'jobs')."
        try:
            job = getattr(self.team, verb)(reference.strip())
        except TeamError as refusal:
            return str(refusal)
        if verb in {"pause", "cancel"} and self.team.stopping(job.id):
            return f"Job {job.id} ({job.member}) will stop after its current step."
        return f"Job {job.id} ({job.member}): {job.status.value}."

    def _why(self, raw: str) -> str:
        """`why 2` explains a ranking; `why did we...` recalls a decision.

        One word, two questions. Splitting on whether a number follows is what
        he would expect, and asking him to remember two verbs is not.
        """
        argument = raw[len("why") :].strip()
        if argument.isdigit():
            return self.deciding.why(raw)
        return self.judgement.why_not(raw)

    def _review(self, _: str) -> str:
        return self.review.compose().render()

    def _next_up(self) -> str:
        return next_up(self.triggers, self.zone)

    def _meeting_call(self, raw: str) -> str:
        """Call the team to the meeting room; `raw` is the owner's words or a bare topic."""
        if self.meetings is None:
            return "Meetings are not set up."
        topic = words_say_meeting(raw)
        if topic is None:  # "/meeting <topic>": the rest is the topic
            topic = raw.strip()
        try:
            meeting = self.meetings.call(topic)
        except MeetingError as problem:
            return str(problem)
        names = ", ".join(m.name for k in meeting.attendees if (m := self._member(k)))
        return f"The team is in the meeting room: {names}. The minutes are in the conversation."

    def _meeting_end(self) -> str:
        if self.meetings is None:
            return "Meetings are not set up."
        try:
            self.meetings.end()
        except MeetingError as problem:
            return str(problem)
        return "The meeting is over; everyone is back at their desks."

    def _member(self, key: str) -> Member | None:
        return self.team.member(key) if self.team is not None else None

    def _status(self) -> str:
        active = [t for t in self.triggers.all() if t.enabled]
        local = self.now().astimezone(self.zone).strftime("%a %d %b, %H:%M")
        return f"{self.agent_name} is running. {len(active)} triggers active. It is {local}."

    def _help(self) -> str:
        return slash.HELP

    def _capture(self, text: str) -> str:
        if not text.strip():
            return "Tell me what to capture: 'task fix the signup bug'."
        result = self.capture.capture(text)
        where = result.project.name if result.project else result.task.project_key
        hedge = " (guessed)" if result.guessed_project else ""
        return f"Noted against {where}{hedge}."

    def _tasks(self) -> str:
        return open_tasks_reply(self.tasks)

    def _complete(self, reference: str) -> str:
        return complete_reply(self.tasks, reference, self.now())

    def _projects(self) -> str:
        lines = [p.describe() for p in self.projects.all()]
        return chr(10).join(lines)

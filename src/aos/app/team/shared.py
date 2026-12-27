"""What the team and its queue both need: the wiring bundle, the error, the limits."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo

from aos.app.agent.loop import See, Talk
from aos.app.events.bus import EventBus
from aos.app.execution.executor import Executor
from aos.app.review.answer_check import Verifier
from aos.app.team.companion import Companion
from aos.app.team.conversation import Conversation
from aos.app.team.facts import Facts
from aos.domain.team.job import Job
from aos.domain.team.members import CHIEF, Member
from aos.domain.work.project import Division
from aos.ports.persistence.member_state import MemberStateRepository
from aos.ports.persistence.studio import JobRepository

Notify = Callable[[str, str, tuple[str, ...]], None]
"""(origin channel, text, files to attach)."""
Preview = Callable[[str, dict[str, str]], str | None]
"""(tool, inputs) -> a file worth showing beside an approval prompt."""

WORKERS_PER_MEMBER = 2


class TeamError(RuntimeError):
    """A request to the team that cannot be carried out as asked."""


def refuse_outside(who: Member, project: str) -> None:
    """Refuse work for a workspace the member does not belong to, saying why."""
    if not who.may_work_in(project):
        where = project or "work with no workspace"
        msg = (
            f"{who.name} ({who.title}) does not work on {where}; "
            f"their workspaces are {', '.join(who.workspaces)}"
        )
        raise TeamError(msg)


def home_project(who: Member, project: str) -> str:
    """The project as asked; with none, a personal member's own single workspace."""
    if project or who.division is not Division.PERSONAL or len(who.workspaces) != 1:
        return project
    return who.workspaces[0]


def hands_up(who: Member, boss: Member | None) -> bool:
    """A personal member handing business to the chief: the job does not carry her workspace."""
    return who.key == CHIEF and boss is not None and boss.division is Division.PERSONAL


@dataclass(frozen=True)
class Wiring:
    """What the team needs from the rest of the system, bundled for the limit."""

    executor: Executor
    talk: Talk
    now: Callable[[], datetime]
    jobs: JobRepository
    notify: Notify
    see: See | None = None
    preview: Preview | None = None
    context: Callable[[], str] = lambda: ""
    max_steps: int = 30
    step_budget_for: Callable[[Job], int] | None = None
    """A job -> the steps it may take when that is more than `max_steps` (0 keeps the default)."""
    verify_claims: bool = True
    """Check each final reply for actions no tool performed."""
    budget: Callable[[str], int] = lambda _member: 0
    """A member's prompt budget in estimated tokens; 0 means no fitting."""
    result_cap: int = 10_000
    """The most characters of one tool result kept when it arrives."""
    talk_for: Callable[[str], Talk] | None = None
    """A member's own model list; without it everyone shares `talk`."""
    eval_talk_for: Callable[[str], Talk] | None = None
    """Like `talk_for`, but its ledger rows carry an `eval:` label, apart from real work."""
    eval_model_talk: Callable[[str, str], Talk] | None = None
    """(member, model ref) -> that one model alone, for `eval --model`; ledger rows `eval:`."""
    zone: tzinfo = UTC
    """The zone a bare deadline is read in."""
    auto_retry_attempts: int = 1
    """Extra attempts a job interrupted by a restart gets."""
    retry_within_hours: int = 6
    """A restart retries a cut-short job only while it is younger than this."""
    events: EventBus | None = None
    """Where job and presence changes are announced; without it nothing is."""
    project_context: Callable[[str, str], str] | None = None
    """A project key and the job brief -> its workspace and the entries relevant to that brief."""
    project_keys: Callable[[], Iterable[str]] | None = None
    """The keys a job may carry as its project; without it only the two stores."""
    workspace_name: Callable[[str], str] | None = None
    """A project key -> its display name when it is a workspace, else empty."""
    paused: Callable[[], bool] = lambda: False
    """True during a global pause: no worker picks a new job until it is false again."""
    holds: Callable[[Job], bool] = lambda _job: False
    """True for a queued job this computer must leave waiting (it is on standby)."""
    companion: Companion | None = None
    """How his personal assistant talks just now; without it her persona stands alone."""
    facts: Facts | None = None
    """The short facts every member is told: owner, speaker, computer, last done."""
    conversation: Conversation | None = None
    """The stored conversation; without it chats keep their thread in memory only."""
    verifier: Verifier | None = None
    """The independent answer check for real jobs; None leaves replies unchecked."""
    eval_verifier: Verifier | None = None
    """The same check, always built, for `eval --verify`; its ledger rows carry `eval:`."""
    route_by_complexity: bool = False
    """Size up each job first: the quick model list for simple ones, a plan for multi-step."""
    quick_steps: int = 4
    """Steps a simple job spends on the quick list before it is promoted to level 2."""
    member_states: MemberStateRepository | None = None
    """Who the owner switched on or off; without it everyone is on and a change is not kept."""
    max_handoff_depth: int = 4
    """How many jobs deep a chain of hand-offs may go (the owner's request is the first)."""
    max_handoffs_per_hour: int = 20
    """The most jobs one member may hand to others in an hour."""
    enforce_qa_for_code: bool = False
    """A finished job in which the engineer changed code goes to QA before it is reported."""

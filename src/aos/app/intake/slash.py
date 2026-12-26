"""Telegram's slash commands: reading them, and the answers that need more than one line.

`/status@my_bot now` is `status`, `now`: Telegram adds the bot's name in groups and
when a command is picked from the menu in some clients. Each command maps to an
existing intake command or a read; nothing here is new behaviour.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from aos.app.intake.execution_commands import ExecutionCommands
from aos.app.team.shared import TeamError
from aos.app.team.team import Team
from aos.domain.marketing.asset import AssetKind
from aos.domain.team.job import JobStatus
from aos.domain.work.project import Project
from aos.ports.channel import SLASH_COMMANDS
from aos.ports.persistence.studio import AssetRepository
from aos.ports.persistence.triggers import TriggerRepository

if TYPE_CHECKING:
    from aos.app.system.actions import SystemActions

log = logging.getLogger(__name__)

WORKSPACE_COMMANDS = ("ghumr", "bazaar", "railzy", "etu")
_PAST = {"pause": "Paused", "resume": "Resumed", "cancel": "Stopped"}
_NOTHING = {
    "pause": "Nothing was running to pause.",
    "resume": "Nothing is paused.",
    "cancel": "Nothing was running to stop.",
}


def parse(raw: str) -> tuple[str, str] | None:
    """(command, rest) for a message starting with a slash, else None."""
    text = raw.strip()
    if not text.startswith("/"):
        return None
    head, _, rest = text[1:].partition(" ")
    return head.split("@", 1)[0].lower(), rest.strip()


def help_text() -> str:
    lines = [f"/{name} - {what}" for name, what in SLASH_COMMANDS]
    return "Commands:\n" + "\n".join(lines) + "\nOr just write what you want."


def workspace_summary(projects: list[Project], team: Team | None, key: str) -> str:
    space = next((p for p in projects if p.key == key and p.is_workspace), None)
    if space is None:
        return f"There is no workspace called {key}. Try /help."
    lines = [space.name, space.objective]
    if space.site:
        lines.append(f"Site: {space.site}")
    if team is None:
        return "\n".join([*lines, "The team is not running."])
    jobs = [j for j in team.board(200) if j.project == key]
    held = {JobStatus.WAITING_INPUT, JobStatus.WAITING_APPROVAL, JobStatus.PAUSED}
    working = sum(j.status.is_in_flight for j in jobs)
    waiting = sum(j.status in held for j in jobs)
    done = sum(j.status.succeeded for j in jobs)
    lines.append(f"Jobs: {working} in progress, {waiting} waiting or paused, {done} done.")
    open_jobs = [j for j in jobs if j.status.is_open][:3]
    lines.extend(f"- {j.status.value}: {j.title[:60]}" for j in open_jobs)
    return "\n".join(lines)


def alarms(triggers: TriggerRepository, zone: ZoneInfo) -> str:
    upcoming = sorted(
        (t for t in triggers.all() if t.enabled and t.next_due_at is not None),
        key=lambda t: t.next_due_at,  # type: ignore[arg-type,return-value]
    )
    if not upcoming:
        return "No alarms or reminders are scheduled."
    lines = []
    for trigger in upcoming[:8]:
        when = trigger.next_due_at.astimezone(zone)  # type: ignore[union-attr]
        lines.append(f"{when.strftime('%a %H:%M')}  {trigger.title}")
    return "Alarms and reminders:\n" + "\n".join(lines)


def recent_videos(assets: AssetRepository) -> str:
    videos = [a for a in assets.recent(60) if a.kind is AssetKind.VIDEO][:8]
    if not videos:
        return "No videos yet."
    lines = [
        f"{a.brand}  {a.status.value}  {(a.title or a.product_title or a.id)[:50]}" for a in videos
    ]
    return "Recent videos:\n" + "\n".join(lines)


def apply_to_jobs(team: Team, verb: str) -> int:
    """Pause, resume or cancel every fitting job through the team's own controls; how many."""
    open_jobs = team.wiring.jobs.open()
    if verb == "resume":
        jobs = [j for j in open_jobs if j.status is JobStatus.PAUSED]
    elif verb == "pause":  # only work that is queued or running, not what waits on the owner
        jobs = [j for j in open_jobs if j.status.is_in_flight]
    else:
        jobs = open_jobs
    if verb != "resume":  # a job under another chosen job goes with it; count it once
        chosen = {j.id for j in jobs}
        jobs = [j for j in jobs if j.parent not in chosen]
    done = 0
    for job in jobs:
        try:
            getattr(team, verb)(job.id)
            done += 1
        except TeamError:
            log.info("could not %s job %s", verb, job.id, exc_info=True)
    return done


def all_jobs(team: Team | None, verb: str) -> str:
    """Pause, resume or emergency-stop (cancel) every job, through the team's own controls."""
    if team is None:
        return "The team is not running."
    done = apply_to_jobs(team, verb)
    if not done:
        return _NOTHING[verb]
    return f"{_PAST[verb]} {done} job{'s' if done != 1 else ''}."


EVERYTHING = {"pause": "pause", "resume": "resume", "stop": "cancel"}
"""The bare slash commands that act on the whole system, and the job verb each stands for."""


def everything(system: SystemActions | None, team: Team | None, command: str) -> str:
    """Bare /pause, /resume and /stop: the whole system when it is wired, else just the jobs."""
    if system is None:
        return all_jobs(team, EVERYTHING[command])
    if command == "pause":
        return system.pause(by="telegram").message
    if command == "resume":
        return system.resume(by="telegram").message
    return system.emergency_stop(by="telegram").message


def send_changes(
    execution: ExecutionCommands,
    team: Team | None,
    approval_id: str,
    feedback: str,
    channel: str,
) -> str:
    """Refuse the approval, then hand the job back to its employee with the owner's note."""
    refusal = execution.deny(f"deny {approval_id}", channel)
    if team is None:
        return refusal
    try:
        job = team.request_changes(approval_id, feedback)
    except TeamError as problem:
        return f"{refusal}\n{problem}"
    if job is None:
        return f"{refusal}\nNo job was waiting on it, so your note went nowhere."
    who = team.member(job.member)
    return f"Sent back to {who.name if who else job.member} with your note."


UNKNOWN = "I do not know /"


def answer(name: str, reads: dict[str, Callable[[], str]]) -> str:
    """The reply to `/name`: a read the router offers, or a line pointing to /help."""
    if name in {"start", "help"}:
        return help_text()
    read = reads.get(name)
    return read() if read else f"{UNKNOWN}{name}. Try /help."


_BARE_ANSWERS = {"approve", "yes", "deny", "refuse", "no"}
_ID_ANSWERS = {"approve", "deny", "changes"}
_PHRASES = {"go ahead": "approve", "decline": "deny"}
_REPLY_ANSWERS = {"yes", "no"}
_APPROVAL_ID = re.compile(r"[0-9a-f]{8}")
POST_COMMAND = re.compile(
    r"(?:post|slot|video)\s+[0-9a-f]{8}(?:\s+.*)?|higgsfield\s+topped\s+up[.!]?", re.IGNORECASE
)
"""`post <approval id> <verb>` or `slot <asset id> <verb>`: what a post card's buttons send;
`video <approval id> <verb>` a paid-video cost card's, and "higgsfield topped up"."""
CHANGES_NOTE = re.compile(r"changes\s+([0-9a-f]{8})\s*:\s*(\S.*)", re.IGNORECASE | re.DOTALL)
"""`changes <id>: what to change` in one message: how a reply to the account asks for changes."""


def decision(text: str) -> str:
    """The message as a decision, or empty when it is anything else (so it is the note).

    A decision is exactly one answer word (case and trailing punctuation ignored),
    `approve|deny|changes <id>`, which is what a button tap sends, `yes|no <id>` or
    `changes <id>: what to change`, which is how a reply without buttons answers.
    """
    if CHANGES_NOTE.fullmatch(text.strip()):
        return text.strip()
    if POST_COMMAND.fullmatch(text.strip()):  # a post card's button: never a note for the manager
        return text.strip().lower()
    plain = text.strip().rstrip(".!?, ").lower()
    plain = _PHRASES.get(plain, plain)
    parts = plain.split()
    if len(parts) == 1 and parts[0] in _BARE_ANSWERS:
        return parts[0]
    if len(parts) == 2 and parts[0] in _ID_ANSWERS:  # noqa: PLR2004 - verb and id
        return plain
    if len(parts) == 2 and parts[0] in _REPLY_ANSWERS and _APPROVAL_ID.fullmatch(parts[1]):  # noqa: PLR2004
        return plain
    return ""


def changes_with_note(
    execution: ExecutionCommands, team: Team | None, raw: str, channel: str
) -> str:
    """`changes <id>: what to change`, all at once: refused and sent back with the note."""
    found = CHANGES_NOTE.fullmatch(raw.strip())
    if found is None:
        return "Say: changes <id>: what to change."
    reference = found[1].lower()
    if team is None or team.job_waiting_on(reference) is None:
        return "Nothing is waiting on that."
    return send_changes(execution, team, reference, found[2].strip(), channel)


HELP = (
    "I understand: now, now <minutes>, plan, replan, why <n>, stop, "
    "brief, mode, mode <name>, shape, review, "
    "idea <what>, ideas, schedule <id> <day>, calendar, supply, "
    "write <id> <platform> <title> | <hook>, bundle <id>, "
    "measured <id> <platform> <views> <followers>, patterns, "
    "decide <what> because <why>, decisions, why did we <thing>, "
    "experiment <what> <n> to <n>, experiments, conclude <id> <n> <learned>, "
    "team, jobs, pause <id>, resume <id>, cancel <id>, retry <id>, "
    "ask <name> <what>, @<name> <what>, "
    "tools, waiting, approve <id>, deny <id>, history, why did you <id>, "
    "next, status, goal, money, tasks, task <what>, "
    "done <n>, projects, footage, footage <n>, "
    "earned <amount> from <source>, spent <amount> on <what>, help."
)

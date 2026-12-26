"""Read-only answers about the team and what is coming up."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from aos.app.team.team import Team
from aos.ports.persistence.triggers import TriggerRepository


def team_status(team: Team | None) -> str:
    if team is None:
        return "The team is not running."
    lines = []
    shown = getattr(team, "states", None)
    states = shown() if callable(shown) else {}
    for member in team.members:
        now = team.presence.presence(member.key)
        doing = f" - {now.doing[:60]}" if now.doing else ""
        state = states.get(member.key, now.state)
        lines.append(f"{member.name} ({member.title}): {state.value}{doing}")
    return "\n".join(lines)


def jobs_list(team: Team | None) -> str:
    if team is None:
        return "The team is not running."
    jobs = team.board(10)
    if not jobs:
        return "No jobs yet."
    return "\n".join(
        f"{j.id} {j.member:<9} {j.status.value:<16} {j.priority.value:<6} {j.title[:60]}"
        for j in jobs
    )


def next_up(triggers: TriggerRepository, zone: ZoneInfo) -> str:
    upcoming = sorted(
        (t for t in triggers.all() if t.enabled and t.next_due_at is not None),
        key=lambda t: t.next_due_at,  # type: ignore[arg-type,return-value]
    )
    if not upcoming:
        return "Nothing is scheduled."
    lines = []
    for trigger in upcoming[:3]:
        when = trigger.next_due_at.astimezone(zone)  # type: ignore[union-attr]
        lines.append(f"{when.strftime('%a %H:%M')}  {trigger.title}")
    return "Next up:\n" + "\n".join(lines)

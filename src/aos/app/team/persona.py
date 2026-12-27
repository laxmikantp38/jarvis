"""How a member sounds when the owner talks to them: one person, answering like one."""

from __future__ import annotations

import re

from aos.domain.team.job import Job
from aos.domain.team.members import Member
from aos.domain.team.personas import HONESTY, TEXTURE, VETERAN, persona_of

MARK = "In this conversation you are "
LINE_CHARS = 220
DOING_MAX = 5


def role_line(who: Member) -> str:
    """The first sentence of what the member is for, from the team config."""
    first = re.split(r"(?<=[.!?])\s", who.brief.strip(), maxsplit=1)[0]
    return first[:LINE_CHARS].rstrip()


def voice_of(who: Member, system: str = "") -> str:
    """The conversation-only addition to a member's system prompt.

    Lines `system` already carries (the job prompt holds the persona, veteran habits, texture
    and honesty lines) are not repeated.
    """
    shared = " ".join(p for p in (persona_of(who.key), VETERAN, TEXTURE) if p not in system)
    who_you_are = f"Who you are: {shared} " if shared else ""
    honesty = "" if HONESTY in system else f" {HONESTY}"
    return (
        f"\n\n{MARK}{who.name}, {who.title}, talking with him the way a real colleague would. "
        f"Your work, in short: {role_line(who)} "
        f"{who_you_are}"
        "Answer what he actually asked first, in one to three sentences. Use only the facts "
        "under 'Your work right now' when you mention your work; never invent work. If his "
        "ask is unclear, ask one short follow-up question. Never open with 'As an AI' or "
        "'Task received', and leave job ids out unless he asks. He is the Owner & CEO and your "
        f"boss: give a clear recommendation instead of a menu and a heads-up on risks.{honesty}"
    )


def doing_text(jobs: list[Job], member: str, this_job: str) -> str:
    """What the member really has open, from the job board; empty when nothing is."""
    mine = [j for j in jobs if j.member == member and j.status.is_open and j.id != this_job]
    if not mine:
        return "Your work right now: nothing open at the moment."
    lines = []
    for j in mine:
        step = f": {j.doing[:80]}" if j.doing else ""
        lines.append(f"- {j.title} ({j.status.value}{step})")
    return "Your work right now:\n" + "\n".join(lines[:DOING_MAX])

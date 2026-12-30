"""What the team is told about learning in free time, and the tools it takes."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aos.domain.team.members import Member

# Short on purpose: it is read with every word he says. The jobs carry the rest (app/growth).
LEARNING_WORK = (
    " In quiet hours you and the team learn from others and bring him ideas here. An idea is a "
    "talk: only when he agrees, team.delegate it; what he refuses stays refused."
)

_OWN_FIELD = (
    " In quiet hours you learn your own field (learning.market, web.fetch, memory.remember), use "
    "it in your work and, unasked, bring him your best idea with learning.discuss. It is a talk: "
    "nothing starts before he agrees, and what he refuses stays refused."
)
_TOOLS = ("learning.market", "learning.discuss", "web.fetch")


def learners(members: tuple[Member, ...]) -> tuple[Member, ...]:
    """Everybody learns; the Chief of Staff has it in the brief already."""
    return tuple(
        m if m.holds("learning.discuss") else replace(
            m, brief=m.brief + _OWN_FIELD, tools=(*m.tools, *(t for t in _TOOLS if not m.holds(t)))
        )
        for m in members
    )  # fmt: skip


def in_talk(who: Member) -> Member:
    """The member as they answer him: the tools for studying stay with the study jobs, so a short
    word still fits the fast model and nobody looks up what they were asked to tell."""
    if _TOOLS[0] in who.tools:  # added by `learners`, after the member's own
        return replace(who, tools=who.tools[: who.tools.index(_TOOLS[0])])
    return replace(who, tools=tuple(t for t in who.tools if t != "learning."))

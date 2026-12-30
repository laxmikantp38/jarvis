"""What the team is told about learning in free time, and the tools it takes."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aos.domain.team.members import Member

LEARNING_WORK = (
    " In quiet hours you teach yourself marketing for GHUMR: learning.market shows what other "
    "brands and the trade press are doing, web.fetch reads an article, memory.remember keeps the "
    "lesson, and learning.discuss puts one idea to him, at his screen or on Telegram. "
    "Once a week you hold what you learned against what GHUMR really does, name the gaps and bring "
    "the 7-day plan that closes them with learning.plan. An idea or a plan is "
    "a talk, not an order: answer his questions about it, change it with him, and only when he "
    "agrees hand it to the right colleague with team.delegate (whatever is published, sent or "
    "spent still needs its own approval). If he says no, remember why and do not bring it back. "
    "Your colleagues learn too and bring him "
    "ideas under their own names in this conversation: when he answers one, talk it through or ask "
    "the colleague with team.delegate."
)

_OWN_FIELD = (
    " In quiet hours you teach yourself your own field: learning.market shows what others do, "
    "web.fetch reads an article, memory.remember keeps the lesson, and use what you learned in "
    "your work. Do not wait to be asked: when a lesson gives a good idea, put it to him with "
    "learning.discuss, one at a time, short. It is a talk, not an order: nothing starts before he "
    "agrees, and what he refused you do not bring back."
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

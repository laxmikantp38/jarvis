"""What the agent is allowed to do without asking.

Four levels, and the default for anything new is L2. That default is the whole
point: a tool registered without a stated level is not assumed harmless, it is
assumed to need permission. Getting this backwards is how an agent ends up
doing something outward-facing that nobody sanctioned.
"""

from __future__ import annotations

from datetime import timedelta
from enum import IntEnum


class Level(IntEnum):
    """Ordered, so "at least L2" is a comparison rather than a set membership."""

    OBSERVE = 0
    """Read, analyse, summarise. No mutation of anything."""
    SAFE = 1
    """Reversible local artifacts: a draft, a task, an issue."""
    APPROVAL = 2
    """Outward-facing or production-affecting. Ask every time."""
    HIGH_RISK = 3
    """Destructive or irreversible. Explicit, never batched, never in advance."""

    @property
    def needs_approval(self) -> bool:
        return self >= Level.APPROVAL

    @property
    def local_ui_only(self) -> bool:
        """A compromised chat channel must not be able to authorise this.

        AD-7 and FR-40: an attacker with the Telegram session can send any
        message they like, so the destructive tier is not reachable from it.
        """
        return self is Level.HIGH_RISK

    @property
    def expiry(self) -> timedelta:
        """An approval is for one action, now - not a window someone can sit on."""
        return _EXPIRY[self]

    def describe(self) -> str:
        return _DESCRIPTION[self]


_EXPIRY = {
    Level.OBSERVE: timedelta(0),
    Level.SAFE: timedelta(0),
    Level.APPROVAL: timedelta(minutes=30),
    Level.HIGH_RISK: timedelta(minutes=5),
}

_DESCRIPTION = {
    Level.OBSERVE: "read only, changes nothing",
    Level.SAFE: "creates something local and reversible",
    Level.APPROVAL: "outward-facing or affects production",
    Level.HIGH_RISK: "destructive or irreversible",
}

# What a tool gets when its registration does not say. Never L0 or L1.
DEFAULT_LEVEL = Level.APPROVAL

POST_TOOLS = frozenset({"marketing.publish", "marketing.paid_video"})
"""A post, or a paid video's cost, waits for him on the phone with its card, so its approval
stays open longer."""
POST_EXPIRY = timedelta(hours=24)
PLAN_TOOL = "growth.propose_plan"
IDEA_TOOL = "growth.suggest_idea"
PLAN_EXPIRY = timedelta(hours=6)
"""The day's marketing plan waits for him longer than a command would (he may be at work)."""


def expiry_for(tool: str, level: Level) -> timedelta:
    """How long a request may wait: 24 h for a post at L2, the level's own window otherwise."""
    if tool in POST_TOOLS and level is Level.APPROVAL:
        return POST_EXPIRY
    if tool in {PLAN_TOOL, IDEA_TOOL} and level is Level.APPROVAL:
        return PLAN_EXPIRY
    return level.expiry

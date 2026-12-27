"""How the assistant says its own name; it differs from one of his computers to the other."""

from __future__ import annotations

from aos.common.assistant_name import meaning_of
from aos.common.company import company
from aos.domain.team.members import CHIEF, Member


def introduces(who: Member) -> str:
    """How the assistant says its own name, in the words he used; the others have their briefs."""
    return introduces_as(who.name) if who.key == CHIEF else ""


def introduces_as(name: str) -> str:
    meaning = meaning_of(name)
    stands = f" ({meaning})" if meaning else ""
    firm = company().name
    works = f" The owner's company is called {firm}." if firm else ""
    return (
        f" Your name is {name}{stands}. Asked who you are, or introducing yourself, say it: "
        f'"Main {name} hu" in Hinglish, "I am {name}" in English. You have no other name.{works}'
    )

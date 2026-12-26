"""The names the local detector listens for, built from configuration alone.

The assistant's name, the extra wake names (`[voice_app] wake_names`, which may be any custom
name) and each team member's first name. Every one opens its member directly. A name shorter
than four letters is too easily heard by chance, so it needs "hey" in front of it. Pure data:
nothing here knows what any name is.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from aos.voice_app.wake import CHIEF, Person, direct_wakes, tokens

SHORT = 4
"""Names with fewer letters than this need "hey <name>"."""
DEFAULT_SENSITIVITY = 0.5


@dataclass(frozen=True, slots=True)
class Name:
    name: str
    """The configured name in lower case: what counters and settings are keyed by."""
    member: str
    phrases: tuple[str, ...]
    """What must be said for it to fire."""
    primary: bool
    """The assistant's own name or a wake name: what may end do not disturb."""


def _words(text: str) -> str:
    return " ".join(t.word for t in tokens(text))


def phrase_for(name: str) -> str:
    """The spoken form: "hey <name>" for a short one."""
    words = _words(name)
    return f"hey {words}" if len(words.replace(" ", "")) < SHORT else words


def names_of(
    assistant: str,
    people: list[Person],
    wake_names: Mapping[str, str],
    extra: tuple[str, ...] = (),
) -> list[Name]:
    """Each name once; the assistant's own name wins, then the wake names, then the team."""
    found: dict[str, Name] = {}

    def add(label: str, member: str, also: tuple[str, ...], primary: bool) -> None:
        key = _words(label)
        if not key or key in found:
            return
        phrases = tuple(dict.fromkeys(phrase_for(p) for p in (label, *also) if _words(p)))
        found[key] = Name(key, member, phrases, primary)

    add(assistant, CHIEF, extra, True)
    usable, _ignored = direct_wakes(dict(wake_names), people, assistant)
    for label, member in usable.items():
        add(label, member, (), True)
    for person in people:
        if person.key != CHIEF and person.name.split():
            add(person.name.split()[0], person.key, (), False)
    return list(found.values())


def sensitivity_of(name: str, default: float, *picked: Mapping[str, float]) -> float:
    """The name's sensitivity (0 strict to 1 eager); a later mapping wins over an earlier one."""
    value = default
    for mapping in picked:
        for key, wanted in mapping.items():
            if _words(key) == name:
                value = wanted
    return min(1.0, max(0.0, float(value)))


def tuning(sensitivity: float) -> tuple[float, float]:
    """(boost score, trigger threshold) for the detector: 0.5 is the trial's 1.5 and 0.15."""
    return round(1.0 + sensitivity, 2), round(0.25 - 0.2 * sensitivity, 3)

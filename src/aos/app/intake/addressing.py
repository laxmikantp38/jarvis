"""Who a message is for, when it starts with a member's name: "Meera, ...", "@meera ...".

Only the very start counts: "tell me what Meera did" names Meera but is not said to her.
A member is named by key, full name or first name, case-insensitive; several names at the
start ("Meera and Ananya, ...") address each of them.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from aos.domain.team.formerly import FORMERLY
from aos.domain.team.members import Member

_GREETING = re.compile(r"(?:hey|hi|hello|ok|okay)\b[\s,]*", re.IGNORECASE)
_WORD = re.compile(r"[^\W\d_]+")
_GAP = re.compile(r"[\s,:;&\-\u2013\u2014]*")
_JOIN = re.compile(r"(?:and|aur)\s+", re.IGNORECASE)
_MORE_WORD = re.compile(r"[\w'\u2019]")
_LONGEST_NAME = 3
"""Words in the longest name tried ("Meera Kapoor" is two)."""
_KEY = "@"
"""Role keys ("qa", "engineer") are ordinary words: they name someone only as "@qa"."""
EVERYDAY_WORDS = frozenset({"dev", "chief", "boss", "max", "will", "mark", "may", "sky", "ray"})
"""First names that are also words ("Dev server is down"): they name someone only when
followed by "," or ":" , or after "@" or a greeting."""


def _names(members: Sequence[Member], *, by_key: bool) -> dict[str, str]:
    """Each way of naming a member -> their key."""
    found = {m.key: m.key for m in members} if by_key else {}
    for m in members:
        full = " ".join(m.name.lower().split())
        if full:
            found.setdefault(full, m.key)
            found.setdefault(full.split()[0], m.key)
    here = {m.key for m in members}
    for old, key in FORMERLY.items():
        if key in here:
            found.setdefault(old, key)
    return found


def _name_at(
    text: str, at: int, members: Sequence[Member], *, greeted: bool
) -> tuple[str, int] | None:
    """The member named at `at` (an optional "@" first) and where the name ends."""
    tagged = text.startswith(_KEY, at)
    if tagged:
        at += 1
    names = _names(members, by_key=tagged)
    words: list[re.Match[str]] = []
    pos = at
    while len(words) < _LONGEST_NAME and (word := _WORD.match(text, pos)) is not None:
        words.append(word)
        if not text.startswith(" ", word.end()):
            break
        pos = word.end() + 1
    for count in range(len(words), 0, -1):  # the longest name first: "Meera Kapoor" over "Meera"
        end = words[count - 1].end()
        said = " ".join(w.group().lower() for w in words[:count])
        if said in names and not _MORE_WORD.match(text, end):
            marked = tagged or greeted or text[end : end + 1] in {",", ":"}
            if said in EVERYDAY_WORDS and not marked:
                continue
            return names[said], end
    return None


def addressed(text: str, members: Sequence[Member]) -> tuple[list[str], str] | None:
    """(the members named at the start, the words for them), or None when nobody is named."""
    said = text.strip()
    greeting = _GREETING.match(said)
    pos = greeting.end() if greeting else 0
    keys: list[str] = []
    while (hit := _name_at(said, pos, members, greeted=greeting is not None)) is not None:
        key, end = hit
        if key not in keys:
            keys.append(key)
        gap = _GAP.match(said, end)
        pos = gap.end() if gap is not None else end
        joined = _JOIN.match(said, pos)
        after = joined.end() if joined is not None else 0
        if joined is not None and _name_at(said, after, members, greeted=True) is not None:
            pos = joined.end()
    rest = said[pos:].strip()
    if not keys or not rest:
        return None
    return keys, rest


_SUFFIXES = (" needs your ok", " needs your approval", " finished", " could not finish")


def replied_to(quoted: str, members: Sequence[Member]) -> str:
    """The key of the member whose message the owner is answering, or empty.

    What a member sends on Telegram starts with their name ("Zara: ...", "GHUMR: Zara: ...",
    "Zara needs your OK: ...", a reminder "Zara needs your approval: ..."); the quoted text of a reply shows who it was. The chief's
    messages carry no name, so a reply to one means the chief, as before.
    """
    lines = quoted.strip().splitlines()
    if not lines:
        return ""
    names = _names(members, by_key=False)
    for piece in lines[0].split(":")[:2]:  # an optional "GHUMR: " label comes first
        said = " ".join(piece.lower().split())
        for suffix in _SUFFIXES:
            said = said.removesuffix(suffix)
        key = names.get(said, "")
        if key:
            return "" if key == "chief" else key
    return ""

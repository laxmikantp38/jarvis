"""Which of his computers a command is for: "on my mac", "office pc pe", or none named.

Only names he gave are matched. A name nobody has, or that two computers share, is asked about;
words that only look like a place ("in hindi", "on youtube") are left in the command.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from aos.app.devices.book import HERE, Peer, plain

MAX_WHO = 5
THIS = frozenset({"this", "this computer", "this pc", "this laptop", "this mac", "here"})
_KIND = re.compile(r"\b(?:mac|macbook|imac|laptop|pc|computer|workstation)\b")
_BEFORE = frozenset({"on", "in"})
_AFTER = frozenset({"pe", "par", "mein"})
_MINE = re.compile(r"^(?:my|mera|mere|meri)\s")
_POLITE = re.compile(r"[\s,]+(?:please|pls|plz)$|[.!\s]+$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Named:
    """The words without the computer's name, and which computer that was."""

    rest: str
    who: str = ""
    """A paired computer's id, `here`, or empty when it has to be asked."""
    ask: str = ""
    mine: bool = False
    """An unknown name after "my": it may still be a song title."""


def find(said: str, here: set[str], peers: Sequence[Peer]) -> tuple[str, str]:
    """(id, question): exactly one computer called this, or what to ask."""
    wanted = plain(said)
    if wanted in THIS or " ".join(said.lower().split()) in THIS:
        return HERE, ""
    matches = [p for p in peers if wanted in p.called()]
    if not matches and wanted in ("mac", "macbook"):
        matches = [p for p in peers if p.os == "mac"]
    here_too = wanted in here
    if len(matches) == 1 and not here_too:
        return matches[0].id, ""
    if here_too and not matches:
        return HERE, ""
    if matches:
        names = [p.name for p in matches] + (["this computer"] if here_too else [])
        return "", f"Which one: {' or '.join(names)}?"
    known = ", ".join(p.name for p in peers)
    return "", f'I do not know a computer called "{wanted[:40]}". I know: {known}.'


def split(text: str, here: set[str], peers: Sequence[Peer]) -> Named | None:
    """None when no computer is named."""
    words = _trimmed(text).split()
    guesses = _guesses(words)
    unknown: Named | None = None
    for rest, said in guesses:
        who, question = find(said, here, peers)
        if who:
            return Named(rest, who)
        if question.startswith("Which"):
            return Named(rest, ask=question)
        mine = _MINE.match(said.lower()) is not None
        kind = _KIND.search(said.lower()) is not None
        if unknown is None and (kind or mine):
            unknown = Named(rest, ask=question, mine=mine and not kind)
    return unknown


def _trimmed(text: str) -> str:
    said = " ".join(text.split())
    while (shorter := _POLITE.sub("", said)) != said:
        said = shorter
    return said


def _guesses(words: list[str]) -> list[tuple[str, str]]:
    """Every (command, name) reading, the likeliest first."""
    found: list[tuple[str, str]] = []

    def add(rest: list[str], who: list[str]) -> None:
        if rest and 0 < len(who) <= MAX_WHO:
            found.append((" ".join(rest).strip(" ,"), " ".join(who).strip(" ,")))

    low = [w.lower().strip(",") for w in words]
    for at in range(len(words) - 1, 0, -1):  # "open chrome on my mac"
        if low[at] in _BEFORE:
            add(words[:at], words[at + 1 :])
    if words and low[0] in _BEFORE:  # "on my mac, open chrome"
        for end in range(min(MAX_WHO, len(words) - 2) + 1, 1, -1):
            add(words[end:], words[1:end])
    for at in range(1, len(words)):
        if low[at] not in _AFTER:
            continue
        if at == len(words) - 1:  # "chrome kholo mac pe"
            for start in range(max(1, at - MAX_WHO), at):
                add(words[:start], words[start:at])
        else:  # "mac pe chrome kholo", "chrome mac pe kholo"
            for start in range(max(0, at - MAX_WHO), at):
                add(words[:start] + words[at + 1 :], words[start:at])
    return found

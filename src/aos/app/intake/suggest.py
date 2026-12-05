"""When a message cannot be placed: say so kindly and offer a few things to tap.

Rule-based and local, no model: the known commands, the workspaces and a few starters.
A message that reads like a real sentence is never held back; only the clearly unclear
(nothing readable, a typo of a command, keyboard mashing) is answered with chips.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable
from dataclasses import dataclass

from aos.domain.work.project import Division, Project

KNOWN = frozenset(
    [
        "next",
        "now",
        "plan",
        "today",
        "schedule",
        "replan",
        "why",
        "stop",
        "drop",
        "cut",
        "status",
        "earned",
        "earn",
        "received",
        "spent",
        "paid",
        "bought",
        "money",
        "net",
        "position",
        "goal",
        "goals",
        "target",
        "task",
        "tasks",
        "todo",
        "done",
        "projects",
        "footage",
        "idea",
        "ideas",
        "reel",
        "reels",
        "calendar",
        "content",
        "supply",
        "write",
        "bundle",
        "publish",
        "measured",
        "measure",
        "patterns",
        "decide",
        "decided",
        "decision",
        "decisions",
        "experiment",
        "try",
        "experiments",
        "conclude",
        "review",
        "weekly",
        "brief",
        "briefing",
        "mode",
        "shape",
        "tools",
        "waiting",
        "pending",
        "approvals",
        "approve",
        "yes",
        "deny",
        "refuse",
        "no",
        "decline",
        "team",
        "floor",
        "jobs",
        "board",
        "pause",
        "resume",
        "cancel",
        "retry",
        "reload",
        "reconnect",
        "ask",
        "history",
        "permission",
        "help",
    ]
)
CHATTY = frozenset(["hi", "hello", "hey", "ok", "okay", "thanks", "thank", "yo", "hmm"])
_MASH = ("asdf", "qwer", "zxcv", "hjkl", "sdfg", "dfgh", "uiop", "wert")
MAX_CHIPS = 3
SHORT_WORD = 4
"""Words this short with no vowel are real (html, npm, pdf, thx), so they go to the chief."""


@dataclass(frozen=True, slots=True)
class Suggestion:
    line: str
    items: tuple[str, ...]

    def as_text(self) -> str:
        """The same thing for a channel with no chips: one line, the options after it."""
        return f"{self.line} " + " · ".join(self.items)


def workspace_names(projects: Iterable[Project]) -> list[str]:
    """The business workspaces by display name, for the "Which workspace?" chips."""
    return [p.name for p in projects if p.division is Division.BUSINESS]


def starters(projects: Iterable[Project]) -> list[str]:
    names = workspace_names(projects)
    picks = [f"Create a {names[0]} campaign"] if names else []
    if len(names) > 1:
        picks.append(f"Check {names[-1]} site")
    return [*picks, "Show today's plan"][:MAX_CHIPS]


def _gibberish(word: str) -> bool:
    letters = [c for c in word if c.isalpha()]
    if word in CHATTY or word in KNOWN:
        return False
    no_vowel = len(letters) > SHORT_WORD and not any(c in "aeiouy" for c in letters)
    stuttering = any(word[i] == word[i + 1] == word[i + 2] for i in range(len(word) - 2))
    return len(letters) < 2 or no_vowel or stuttering or any(m in word for m in _MASH)  # noqa: PLR2004


def check(raw: str, projects: list[Project]) -> Suggestion | None:
    """A suggestion when the message is empty, unreadable or a typo of a command; else None."""
    words = raw.strip().lower().split()
    sorry = "I didn't catch that. Did you mean:"
    if not words or not any(c.isalpha() for c in raw):
        return Suggestion(sorry, tuple(starters(projects)))
    if len(words) > 1:
        return None
    word = words[0]
    known = {p.key for p in projects} | {p.name.lower() for p in projects}
    if word in KNOWN or word in known:
        return None
    close = difflib.get_close_matches(word, sorted(KNOWN), n=MAX_CHIPS, cutoff=0.78)
    if close:
        return Suggestion("Did you mean:", tuple(close))
    if _gibberish(word):
        return Suggestion(sorry, tuple(starters(projects)))
    return None


def unknown_command(line: str, projects: list[Project]) -> Suggestion:
    return Suggestion(line + " Did you mean:", tuple(starters(projects)))

"""How big a request is, read from its words alone: no model call, no thread.

Four levels: 1 simple (greetings, short questions, sums), 2 contextual (earlier talks, the
workspaces, tasks), 3 analytical (comparisons, research, recommendations, or any action) and
4 multi-step (campaigns, launches, several actions). When two levels fit, the higher one wins,
and a message that asks for an action is never simple.
"""

from __future__ import annotations

import re
from enum import IntEnum


class Level(IntEnum):
    SIMPLE = 1
    CONTEXTUAL = 2
    ANALYTICAL = 3
    MULTI_STEP = 4

    @property
    def label(self) -> str:
        return self.name.lower().replace("_", "-")


ACTIONS = (
    "mak", "made", "publish", "deploy", "fix", "build", "built", "creat", "send", "sent",
    "delegat", "generat", "render", "upload", "schedul", "implement", "instal", "draft",
    "design", "edit", "updat", "delet", "remov", "writ", "wrote", "post", "launch", "remind",
    "shoot", "record", "ship", "migrat", "book",
)  # fmt: skip
"""Word starts that name a tool-like action."""
ACTION_WORDS = frozenset({
    "add", "adds", "added", "adding", "run", "runs", "change", "changes", "changed",
    "bana", "banao", "banado", "banana", "banaiye", "banaye", "banake", "bhej", "bhejo",
    "bhejdo", "bhejna", "likh", "likho", "likhdo", "likhna", "likhe", "likhiye", "daal",
    "daalo", "daaldo", "karo", "kardo", "karna",
})  # fmt: skip
"""Whole words that name an action (a start like 'add' would also catch 'address')."""
MULTI = (
    "campaign", "launch", "rollout", "roll out", "roadmap", "website", "redesign", "migrat",
    "overhaul", "end to end", "end-to-end", "step by step", "whole team", "everyone",
)  # fmt: skip
"""Starts and phrases of work that runs over several steps or people."""
PLANS = ("plan", "strateg", "calendar")
ANALYSIS = (
    "compar", "analy", "research", "investigat", "recommend", "evaluat", "assess", "audit",
    "review", "diagnos", "debug", "opportunit", "improv", "optimi", "report", "insight",
    "trend", "forecast", "tulna", "which is better", "best way",
)  # fmt: skip
ANALYSIS_WORDS = frozenset({"why", "versus", "vs", "pros", "cons", "kyun", "kyon", "kyu"})
CONTEXT = (
    "remember", "recall", "last time", "last week", "last month", "yesterday", "earlier",
    "previous", "decid", "discuss", "agreed", "you said", "told you", "status", "progress",
    "pending", "task", "project", "ghumr", "bazaar", "railzy", "unmapped", "brand", "catalog",
    "product", "order", "stock", "sales", "customer", "pichli", "pichle", "pichhle", "humne",
    "hamne", "hamar",
)  # fmt: skip
CONTEXT_WORDS = frozenset({
    "our", "ours", "my", "mine", "we", "us", "yaad", "kal", "maine", "mera", "meri", "mere",
})  # fmt: skip
"""Short words matched whole, so 'us' does not catch 'use' nor 'we' catch 'week'."""
SHORT_WORDS = 25
"""Longer than this, a message is at least contextual."""
LONG_WORDS = 60
"""Longer than this, at least analytical."""
SEVERAL = 2
"""Actions, or multi-step markers, that make a request multi-step."""
MANY_QUESTIONS = 3

_WORD = re.compile(r"[a-z0-9%'-]+")


def _starts(words: list[str], joined: str, starts: tuple[str, ...]) -> set[str]:
    """The entries found: a phrase anywhere in the text, a single word at a word's start."""
    found = set()
    for start in starts:
        if " " in start:
            if f" {start}" in joined:
                found.add(start)
        elif any(w.startswith(start) for w in words):
            found.add(start)
    return found


def _actions(words: list[str], joined: str) -> set[str]:
    found = _starts(words, joined, ACTIONS) | {w for w in words if w in ACTION_WORDS}
    if " kar do" in joined:
        found.add("kar do")
    return found


def level_of(text: str) -> Level:
    """The level of one request; see the module docstring."""
    joined = " " + " ".join(_WORD.findall(text.lower())) + " "
    words = joined.split()
    if not words:
        return Level.SIMPLE
    actions = _actions(words, joined)
    multi = _starts(words, joined, MULTI)
    plans = _starts(words, joined, PLANS)
    several = len(actions) >= SEVERAL or len(multi) >= SEVERAL
    if several or (multi and (actions - multi or plans)) or (plans and actions):
        return Level.MULTI_STEP
    if actions or multi or plans or len(words) > LONG_WORDS:
        return Level.ANALYTICAL
    if _starts(words, joined, ANALYSIS) or ANALYSIS_WORDS.intersection(words):
        return Level.ANALYTICAL
    contextual = _starts(words, joined, CONTEXT) or CONTEXT_WORDS.intersection(words)
    if contextual or len(words) > SHORT_WORDS or text.count("?") >= MANY_QUESTIONS:
        return Level.CONTEXTUAL
    return Level.SIMPLE

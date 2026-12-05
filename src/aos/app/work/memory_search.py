"""Turning free text into a safe full-text query for project memory."""

from __future__ import annotations

import re

MAX_WORDS = 16


def words_of(text: str) -> list[str]:
    """The distinct words of `text`, lower-cased, in order, at most MAX_WORDS."""
    seen: dict[str, None] = {}
    for word in re.findall(r"\w+", text.lower()):
        seen.setdefault(word)
    return list(seen)[:MAX_WORDS]


def match_query(text: str) -> str:
    """`"any"* OR "word"*` from the words of `text`; empty when it has none.

    Every word is quoted and given a prefix star, so nothing the user typed can act as
    search syntax.
    """
    return " OR ".join(f'"{w}"*' for w in words_of(text))

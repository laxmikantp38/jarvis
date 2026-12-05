"""A short, human version of a long reply, for the chat line only.

The full text is always stored; this is how much of it the chat shows before "Details".
"""

from __future__ import annotations

import re

MAX_CHARS = 220
MAX_SENTENCES = 2
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_LEAD_MARKS = re.compile(r"^\s*(?:#{1,6}\s+|[-*]\s+|\d+[.)]\s+)")


def _plain(line: str) -> str:
    return _LEAD_MARKS.sub("", line).replace("**", "").strip()


def brief_of(text: str) -> str | None:
    """The first one or two sentences (at most about 220 characters).

    None when the text is already that short."""
    paragraph = next((p for p in (_plain(line) for line in text.splitlines()) if p), "")
    sentences = [s for s in _SENTENCE_END.split(paragraph) if s]
    short = ""
    for sentence in sentences[:MAX_SENTENCES]:
        joined = f"{short} {sentence}".strip()
        if short and len(joined) > MAX_CHARS:
            break
        short = joined
    if len(short) > MAX_CHARS:
        short = short[: MAX_CHARS - 1].rstrip(" ,;:") + "…"
    if not short or short == text.strip():
        return None
    return short

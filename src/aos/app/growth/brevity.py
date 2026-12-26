"""Kabir's Telegram messages are short: only what the owner needs to decide or know.

The detail stays in the app and the job result; this only trims what goes to the phone.
"""

from __future__ import annotations

LIMIT = 500
"""Characters of one message or card body (`[growth] message_max_chars`)."""
ELLIPSIS = "..."


def compact(text: str, limit: int = LIMIT) -> str:
    """The text cut cleanly at a line or word end within `limit` characters, with '...'."""
    lines = [" ".join(line.split()) for line in text.strip().splitlines()]
    shown = "\n".join(line for line in lines if line)
    if len(shown) <= limit:
        return shown
    room = max(limit - len(ELLIPSIS), 1)
    cut = shown[:room]
    for mark in ("\n", " "):
        at = cut.rfind(mark)
        if at >= room // 2:
            cut = cut[:at]
            break
    return cut.rstrip(" ,;:-\n") + ELLIPSIS


def one_line(text: str, limit: int) -> str:
    return compact(" ".join(text.split()), limit)


BREVITY_RULE = (
    "TELEGRAM IS SHORT: every message to the owner (plan, idea, summary, question, reminder) "
    "holds only what he must decide or know, in plain words: no background, no data dumps, no "
    "lists of metrics, no team-discussion transcript. The detail stays in your job result. "
    "Plan: one line per reel (product, time) and a reason of at most 8 words, then the choice. "
    "Idea: the idea in one line, the one key number or reason, the cost, then the choice. "
    "Daily summary: 2-4 lines (reels made, waiting on him, published, one thing needing "
    f"attention). A message over {LIMIT} characters is cut. When you delegate work, tell your "
    "colleague not to message the owner: they report to you and you write the one short message."
)

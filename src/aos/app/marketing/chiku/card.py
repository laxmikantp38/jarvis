"""The words of a Chiku reel's approval card on Telegram: short, exact, readable on a phone.

Product, price, sizes, the caption, where it goes and which song was chosen, under 700
characters. The facts reach the card as asset notes (written here, read back here), so the generic
post card needs no knowledge of Chiku beyond calling `card_html`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape

LIMIT = 700
TEST_LINE = "\U0001f9ea <b>TEST MODE</b>: nothing goes public"
LIVE_LINE = "\U0001f7e2 <b>LIVE</b>: goes public when you approve"
_PRODUCT = "Product: "
_MUSIC = "Music: "
_WHY = "Music why: "
_LOCAL_TAIL = re.compile(r"\s+-\s+local track embedded.*$")


def format_inr(amount: int) -> str:
    """1979 -> 1,979 and 123456 -> 1,23,456 (Indian digit grouping)."""
    digits = str(abs(int(amount)))
    if len(digits) <= 3:  # noqa: PLR2004 - a plain three digits
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*groups, tail])


def product_note(name: str, price: int, sizes: str) -> str:
    return f"{_PRODUCT}{name} | Rs {format_inr(price)} | {sizes or '-'}"


def music_notes(label: str, reason: str) -> tuple[str, ...]:
    return (
        f"{_MUSIC}{label} - local track embedded in the file (not Instagram licensed audio).",
        f"{_WHY}{reason}",
    )


@dataclass(frozen=True)
class Facts:
    name: str
    price: str
    sizes: str
    caption: str
    accounts: str
    music: str
    why: str
    live: bool
    approval_id: str
    version: str


def facts_from_notes(notes: tuple[str, ...]) -> tuple[str, str, str, str, str]:
    """(name, price, sizes, music, why) read back from an asset's notes."""
    name = price = sizes = music = why = ""
    for note in notes:
        if note.startswith(_PRODUCT):
            parts = note.removeprefix(_PRODUCT).rsplit(" | ", 2)
            if len(parts) == 3:  # noqa: PLR2004 - name, price, sizes
                name, price, sizes = parts[0], parts[1].removeprefix("Rs "), parts[2]
        elif note.startswith(_MUSIC):
            music = _LOCAL_TAIL.sub("", note.removeprefix(_MUSIC))
        elif note.startswith(_WHY):
            why = note.removeprefix(_WHY)
    return name, price, sizes, music, why


def card_html(facts: Facts) -> str:
    """Telegram HTML; the caption is cut to what the 700 characters leave."""
    price = f"\u20b9{facts.price}" if facts.price else ""
    money = " \u00b7 ".join(x for x in (price, facts.sizes if facts.sizes != "-" else "") if x)
    song = f"\U0001f3b5 <b>Music:</b> {escape(facts.music or 'none (muted)')}"
    if facts.why:
        song += f" ({escape(facts.why)})"
    head = [
        "\U0001f3ac <b>GHUMR reel from Chiku</b>",
        f"<b>{escape(facts.name or 'GHUMR product')}</b>",
        escape(money),
        LIVE_LINE if facts.live else TEST_LINE,
        f"\U0001f4cd {escape(facts.accounts)}",
        song,
    ]
    foot = f"<i>approval {escape(facts.approval_id)} \u00b7 v{escape(facts.version)}</i>"
    used = len("\n".join([*head, foot])) + len("<blockquote></blockquote>") + 8
    room = max(60, LIMIT - used)
    caption = " ".join(facts.caption.split())
    if len(caption) > room:
        caption = caption[: room - 1].rsplit(" ", 1)[0] + "\u2026"
    return "\n".join([*head, f"<blockquote>{escape(caption)}</blockquote>", foot])

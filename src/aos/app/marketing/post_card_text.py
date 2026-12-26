"""The approval card's words, laid out for Telegram: a title, then one section per thing to read.

Telegram HTML (bold, italics, quote blocks) so a long card still reads at a glance on a phone.
Every value from a post is escaped, so a caption can never break the layout.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

QUOTE_LIMIT = 1200
"""A caption or description longer than this is cut on the card (the post keeps it whole), so
the whole card stays inside Telegram's 4,096-character message."""

TEST_LINE = "🧪 <b>TEST MODE</b>: nothing goes public"
LIVE_LINE = "🟢 <b>LIVE</b>: this goes public when you approve"


@dataclass(frozen=True, slots=True)
class CardFacts:
    brand: str
    title: str
    accounts: str
    live: bool
    when: str
    qa_passed: bool
    captions: tuple[tuple[str, str], ...]
    """(heading, words) per caption shown; one pair when every platform says the same."""
    hashtags: tuple[str, ...]
    link: str
    cta: str
    youtube: tuple[tuple[str, str], ...]
    """(label, value) rows for the upload; empty when YouTube is not on the card."""
    footer: str
    note: str = ""


def card_html(facts: CardFacts) -> str:
    lines = [
        f"📣 <b>{escape(facts.brand)} · post for your approval</b>",
        f"<b>{escape(facts.title)}</b>",
        "",
        LIVE_LINE if facts.live else TEST_LINE,
        f"📍 <b>Where:</b> {escape(facts.accounts)}",
        f"🗓 <b>When:</b> {escape(facts.when)}",
        f"🔍 <b>Check:</b> {'✅ passed' if facts.qa_passed else '❌ not passed'}",
    ]
    for heading, words in facts.captions:
        lines += ["", f"<b>{escape(heading)}</b>", _quote(words)]
    if facts.hashtags:
        lines += ["", "<b>#️⃣ Hashtags</b>", escape(" ".join(facts.hashtags))]
    details = [("🔗 Link", facts.link), ("👉 Button", facts.cta)]
    shown = [(label, value) for label, value in details if value]
    if shown:
        lines.append("")
        lines += [f"<b>{label}:</b> {escape(value)}" for label, value in shown]
    if facts.youtube:
        lines += ["", "<b>▶️ YouTube</b>"]
        for label, value in facts.youtube:
            if label == "Description":
                lines += ["<b>Description:</b>", _quote(value)]
            else:
                lines.append(f"<b>{escape(label)}:</b> {escape(value or '-')}")
    if facts.note:
        lines += ["", f"📌 {escape(facts.note)}"]
    lines += ["", f"<i>{escape(facts.footer)}</i>"]
    return "\n".join(lines)


def _quote(words: str) -> str:
    shown = words.strip() or "-"
    if len(shown) > QUOTE_LIMIT:
        shown = shown[:QUOTE_LIMIT].rsplit(" ", 1)[0] + " … (cut here; the post has it all)"
    return f"<blockquote>{escape(shown)}</blockquote>"

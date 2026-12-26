"""Catchy, safe poster words for a reel: headline and tagline suggestions and their checks.

Pure functions, no model. The pairs follow GHUMR's festive posters ("Party Pink" with "Playful,
Festive & Chic"): a colour-and-mood headline of 1-3 words and a tagline of at most 6 words, led by
the season of the date. The safety rules are the brand's: no prices, discounts or false urgency,
no "AI" or "UGC" in frame, no material or quality claim the product data does not state.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from zlib import crc32

HEADLINE_WORDS, TAGLINE_WORDS = 3, 6
CHRISTMAS, NEW_YEAR, FESTIVE = "christmas", "new_year", "festive"

_UNSAFE = (
    (re.compile(r"[\d₹%$]|\brs\b|\binr\b", re.IGNORECASE), "a price, number or percentage"),
    (
        re.compile(
            r"\b(off|sale|discounts?|deals?|offers?|cheap|free|bogo|clearance|coupon)\b",
            re.IGNORECASE,
        ),
        "a discount or offer",
    ),
    (
        re.compile(
            r"\b(hurry|limited|last chance|last few|only today|today only|ends|now or never|"
            r"selling fast|running out|grab|don'?t miss|stock)\b",
            re.IGNORECASE,
        ),
        "false urgency",
    ),
    (re.compile(r"\b(ai|a\.i\.|ugc|generated|synthetic)\b", re.IGNORECASE), "an AI/UGC label"),
)
_CLAIMS = re.compile(
    r"\b(silk|cotton|georgette|chiffon|velvet|linen|satin|organza|net|pure|premium|luxury|"
    r"best|finest|top quality|handmade|handwoven|authentic|original|certified|genuine)\b",
    re.IGNORECASE,
)
_GENERIC = (
    "beautiful dress", "new collection", "best quality", "new arrival", "new arrivals",
    "latest collection", "latest trending", "trending now", "top quality", "buy now",
    "shop now", "must have", "pretty dress", "check this out", "new design", "nice dress",
    "good quality", "high quality", "latest design", "new look", "hot deal", "beautiful saree",
    "beautiful kurta", "beautiful",
)  # fmt: skip
_COLOURS = (
    (("rani", "pink", "magenta", "fuchsia", "rose"), "Pink"),
    (("red", "crimson", "scarlet"), "Red"),
    (("maroon", "wine", "burgundy", "plum", "purple", "mauve"), "Plum"),
    (("gold", "golden", "mustard", "yellow"), "Gold"),
    (("green", "emerald", "olive", "teal", "mint"), "Green"),
    (("blue", "navy", "indigo", "turquoise"), "Blue"),
    (("white", "ivory", "cream", "beige", "off-white"), "Ivory"),
    (("orange", "peach", "coral", "rust"), "Peach"),
    (("black", "charcoal"), "Black"),
)
_COLOUR_WORDS = frozenset(c.lower() for _, c in _COLOURS) | {"red", "green", "gold"}
_STOP = frozenset({"the", "a", "an", "of", "in", "for", "and", "to", "with", "&"})
_HEADLINES = {
    CHRISTMAS: (
        "Christmas {c}", "{c} Sparkle", "Merry & Bright", "{c} Cheer", "Candlelight Edit",
        "Jingle Glow", "Christmas Glow",
    ),
    NEW_YEAR: (
        "New Year {c}", "{c} Midnight", "Ring In Style", "Fresh Start Glam", "{c} Sparkle",
        "Midnight Glow", "New Year Looks",
    ),
    FESTIVE: (
        "Party {c}", "{c} Glow", "Celebration Styles", "Gathering Glow", "{c} Parade",
        "Festive Edit", "Festive Favourites",
    ),
}  # fmt: skip
_TAGLINES = {
    CHRISTMAS: (
        "For Bright Celebrations", "A Festive Favourite", "Made for Merry Nights",
        "Dress the Season", "Glow Into the Party",
    ),
    NEW_YEAR: (
        "Begin the Year in Style", "Sparkle Into Midnight", "Start Fresh, Shine Bright",
        "Ring In the New", "For Every Special Moment",
    ),
    FESTIVE: (
        "Playful, Festive & Chic", "For Every Special Moment", "Made to Turn Heads",
        "Elegant Hues for Every Gathering", "Easy Grace, Every Day",
    ),
}  # fmt: skip
_KINDS = (
    (("anarkali", "lehenga", "gown"), "Twirl"),
    (("saree", "sari"), "Drape"),
    (("kurta", "kurti", "co-ord", "coord", "set"), "Edit"),
)


@dataclass(frozen=True, slots=True)
class Copy:
    headline: str
    tagline: str = ""

    def line(self) -> str:
        return f"{self.headline} | {self.tagline}" if self.tagline else self.headline


def season(day: date) -> str:
    """Christmas to the 25th of December, New Year to the 5th of January, festive otherwise."""
    if day.month == 12 and day.day <= 25:  # noqa: PLR2004
        return CHRISTMAS
    if (day.month == 12 and day.day > 25) or (day.month == 1 and day.day <= 5):  # noqa: PLR2004
        return NEW_YEAR
    return FESTIVE


def unsafe_reason(text: str, product_text: str = "") -> str:
    """Why these words may not go in frame, or empty. Materials and quality words pass only
    when the product's own text says them."""
    for pattern, what in _UNSAFE:
        if pattern.search(text):
            return what
    own = product_text.lower()
    for found in _CLAIMS.findall(text):
        if found.lower() not in own:
            return f"a claim ({found}) the product data does not state"
    return ""


def is_generic(headline: str) -> bool:
    plain = " ".join(re.sub(r"[^a-z ]", " ", headline.lower()).split())
    return any(plain == g or plain.startswith(g + " ") or plain.endswith(" " + g) for g in _GENERIC)


def limit_problems(headline: str, tagline: str) -> list[str]:
    """Plain lines for a headline over 3 words or a tagline over 6."""
    problems: list[str] = []
    if len(headline.split()) > HEADLINE_WORDS:
        problems.append(f"the headline {headline!r} is over {HEADLINE_WORDS} words")
    if len(tagline.split()) > TAGLINE_WORDS:
        problems.append(f"the tagline {tagline!r} is over {TAGLINE_WORDS} words")
    return problems


def key_words(headline: str) -> frozenset[str]:
    """The words that make a headline its own: not filler, not just a colour."""
    words = {w for w in re.findall(r"[a-z]+", headline.lower()) if w not in _STOP}
    return frozenset(words - _COLOUR_WORDS)


def repeats(headline: str, recent: list[str]) -> str:
    """The recent headline this one repeats (the same, or sharing its distinctive word)."""
    mine = key_words(headline)
    same = " ".join(re.findall(r"[a-z]+", headline.lower()))
    for other in recent:
        if " ".join(re.findall(r"[a-z]+", other.lower())) == same or (mine & key_words(other)):
            return other
    return ""


def colour_of(text: str) -> str:
    words = set(re.findall(r"[a-z-]+", text.lower()))
    for names, shown in _COLOURS:
        if words & set(names):
            return shown
    return ""


def suggest(  # noqa: PLR0913 - what the product says, the date, how many
    title: str,
    description: str = "",
    category: str = "",
    day: date | None = None,
    *,
    count: int = 4,
    avoid: list[str] | None = None,
) -> list[Copy]:
    """Up to `count` different, safe headline and tagline pairs for this product and date,
    skipping any that repeat one in `avoid`. Several come back so the agent picks the catchiest."""
    today = day or date.today()
    mood = season(today)
    own = f"{title} {description} {category}"
    colour = colour_of(own)
    kind = next(
        (word for names, word in _KINDS if set(re.findall(r"[a-z-]+", own.lower())) & set(names)),
        "",
    )
    spin = crc32(title.lower().encode("utf-8"))
    tags = _TAGLINES[mood]
    phrases = _HEADLINES[mood]
    heads = [p.format(c=colour) for p in phrases if colour or "{c}" not in p]
    if colour and kind:
        heads.insert(1, f"{colour} {kind}")
    start = spin % len(heads) if heads else 0
    heads = heads[start:] + heads[:start]
    out: list[Copy] = []
    seen: set[str] = set()
    for index, headline in enumerate(heads):
        headline = " ".join(headline.split())  # noqa: PLW2901
        tagline = tags[(spin // 7 + index) % len(tags)]
        if (
            headline in seen
            or len(headline.split()) > HEADLINE_WORDS
            or unsafe_reason(f"{headline} {tagline}", own)
            or repeats(headline, avoid or [])
        ):
            continue
        seen.add(headline)
        out.append(Copy(headline, tagline))
        if len(out) >= count:
            break
    return out


def brief_rule(day: date) -> str:
    """The copy rule for a brief: the limits, the safety rules and three examples for the date."""
    examples = "; ".join(c.line() for c in suggest("festive red anarkali", day=day, count=3))
    return (
        "WORDS ON THE REEL: pass catchy poster words per scene (marketing.make_video `headlines`, "
        "one 'headline | tagline' line per scene, or headline and tagline in each scene). Headline "
        f"1-{HEADLINE_WORDS} words, tagline max {TAGLINE_WORDS} words; led by the product's "
        "colour, the occasion or the mood, vivid and active, a feeling not a spec, different on "
        "every reel and not repeating the week's headlines; no filler like 'Beautiful dress' or "
        "'New collection'. No prices, discounts, false urgency, 'AI' or 'UGC', and no material or "
        f"quality claim the product page does not state. Today's season is {season(day)}"
        f"{' (Christmas and New Year, never Diwali)' if season(day) != FESTIVE else ''}. "
        f"For example: {examples}."
    )

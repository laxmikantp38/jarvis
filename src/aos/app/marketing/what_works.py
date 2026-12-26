"""'What is working' for a brand, in words the content team can act on.

Read from the post results: the best and worst measured posts with their real
numbers, the look and headline pattern that win on average, and a call for
the next post - reuse the winner about 7 times in 10, try a deliberate variant
about 3 times in 10, and say which. Under five measured posts there is no
winner yet; the report says so, quotes no numbers, and rotates the styles.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Callable

from aos.app.marketing.results import PostRecord
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec

MIN_MEASURED = 5
REUSE_SHARE = 0.7
STYLES = ("poster", "editorial", "bold", "minimal")
TONES = ("light", "dark")
WHAT_WORKS = "marketing.what_works"

SPECS = (
    ToolSpec(
        WHAT_WORKS,
        "what has worked in this brand's published posts, and what to make next",
        "none",
        Level.OBSERVE,
        inputs=("brand",),
        idempotent=True,
        reads_untrusted_content=False,
        guidance=(
            "Ask before making a post. Follow its call: reuse the winning look about 7 in 10 "
            "posts, try the named variant about 3 in 10, and say in your reply which you did. "
            "Never quote numbers it did not give."
        ),
    ),
)


def report(records: list[PostRecord], roll: Callable[[], float] = random.random) -> str:
    """The section for the daily brief and the answer of marketing.what_works."""
    published = [r for r in records if r.published_at]
    measured = [r for r in published if r.measured]
    lines = [f"What's working: {len(published)} published image post(s), {len(measured)} measured."]
    if len(measured) < MIN_MEASURED:
        lines.append(
            f"Not enough measured posts yet ({len(measured)} of {MIN_MEASURED}), so there is no "
            "winner and no numbers to quote. Rotate the looks evenly; "
            f"next: {_rotation(records)}."
        )
        return "\n".join(lines)
    ranked = sorted(measured, key=lambda r: r.engagement, reverse=True)
    lines.append("Best: " + "; ".join(_line(r) for r in ranked[:3]))
    lines.append("Weakest: " + "; ".join(_line(r) for r in ranked[-2:]))
    style, tone, pattern = (
        _winner(measured, lambda r: r.style),
        _winner([r for r in measured if r.tone], lambda r: r.tone),
        _winner(measured, lambda r: r.pattern),
    )
    look = f"style {style}" + (f", tone {tone}" if tone else "")
    lines.append(f"Winning pattern: {look}, headline '{pattern}' (by average engagement).")
    if roll() < REUSE_SHARE:
        lines.append(f"Next post: REUSE the winner - {look}, a '{pattern}' headline.")
    else:
        lines.append(
            f"Next post: TRY A VARIANT - {_variant(style, tone, measured)}; keep the rest."
        )
    return "\n".join(lines)


def _line(record: PostRecord) -> str:
    reach = f", reach {record.reach}" if record.reach else ""
    return (
        f"{record.product_title or record.product_url} ({record.look}, "
        f"'{record.headline}'): engagement {record.engagement}{reach}"
    )


def _winner(records: list[PostRecord], key: Callable[[PostRecord], str]) -> str:
    groups: dict[str, list[int]] = defaultdict(list)
    for record in records:
        groups[key(record)].append(record.engagement)
    if not groups:
        return ""
    return max(groups, key=lambda name: sum(groups[name]) / len(groups[name]))


def _variant(style: str, tone: str, measured: list[PostRecord]) -> str:
    """Change one thing: the other tone of a poster, else the least-tried style."""
    if style == "poster" and tone:
        return f"style poster, tone {'dark' if tone == 'light' else 'light'}"
    tried = Counter(record.style for record in measured)
    other = min((s for s in STYLES if s != style), key=lambda s: tried[s])
    return f"style {other}"


def _rotation(records: list[PostRecord]) -> str:
    """The least-made style so far (ties in STYLES order), and for a poster the rarer tone."""
    made = Counter(record.style for record in records)
    style = min(STYLES, key=lambda s: made[s])
    if style != "poster":
        return f"style {style}"
    tones = Counter(record.tone or "light" for record in records if record.style == "poster")
    return f"style poster, tone {min(TONES, key=lambda t: tones[t])}"

"""The words a motion-edit reel shows: the agent's headline and tagline per beat, made safe.

The agent's own lines come first (`headlines`, then each scene's headline and tagline, then a
plain scene caption as a headline). A line that breaks the brand's safety rules or is generic is
replaced by a suggestion from `reel_copy` for this product and date, so a reel never goes out
with a price, a discount or filler in frame. Without any line, suggestions fill the beats.
"""

from __future__ import annotations

from datetime import date

from aos.app.marketing import reel_copy
from aos.app.marketing.reel_qa import headlines_of
from aos.domain.marketing.asset import Asset
from aos.ports.media import PosterLine, Product, VideoBrief

BEATS = 3


def recent_headlines(assets: list[Asset]) -> list[str]:
    return [h for a in assets for h, _ in headlines_of(a)]


def beats(
    product: Product, brief: VideoBrief, recent: list[str], day: date
) -> tuple[PosterLine, ...]:
    """Up to BEATS safe poster lines for this reel."""
    given = list(brief.headlines) or [
        PosterLine(s.headline or s.caption, s.tagline) for s in brief.scenes
    ]
    own = f"{product.title} {product.description} {product.category}"
    fresh = iter(
        reel_copy.suggest(
            product.title, product.description, product.category, day, count=8, avoid=recent
        )
    )
    taken: list[str] = []
    out: list[PosterLine] = []
    for line in given:
        if len(out) >= BEATS:
            break
        head, tag = line.headline.strip(), line.tagline.strip()
        if not head:
            continue
        if _bad(head, tag, own) or reel_copy.repeats(head, taken):
            replacement = next(fresh, None)
            if replacement is None:
                continue
            head, tag = replacement.headline, replacement.tagline
        taken.append(head)
        out.append(PosterLine(head, tag))
    for extra in fresh:
        if len(out) >= BEATS:
            break
        if not reel_copy.repeats(extra.headline, taken):
            taken.append(extra.headline)
            out.append(PosterLine(extra.headline, extra.tagline))
    return tuple(out)


def _bad(head: str, tag: str, own: str) -> bool:
    return bool(reel_copy.unsafe_reason(f"{head} {tag}", own)) or reel_copy.is_generic(head)


def parse_lines(text: str) -> tuple[PosterLine, ...]:
    """'Party Pink | Playful, Festive & Chic' per line (or per ';'): the tool's `headlines`."""
    rows = [r.strip() for r in text.replace(";", "\n").splitlines() if r.strip()]
    lines = []
    for row in rows:
        head, _, tag = row.partition("|")
        if head.strip():
            lines.append(PosterLine(head.strip(), tag.strip()))
    return tuple(lines)

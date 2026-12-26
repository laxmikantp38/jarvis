"""QA for a motion-edit reel's poster words, read back from the notes the render left.

The renderer writes `poster-logo: yes|no`, one `poster-text: headline | tagline` per text beat and
`poster-warning: ...` where the layout could not keep the words off the face or garment. Failures
(problems) are the hard rules; the rest are warnings the manager sees in the QA notes.
"""

from __future__ import annotations

from aos.app.marketing import reel_copy
from aos.domain.marketing.asset import MOTION_EDIT, Asset

TEXT, LOGO, WARNING = "poster-text:", "poster-logo:", "poster-warning:"


def headlines_of(asset: Asset) -> list[tuple[str, str]]:
    """(headline, tagline) of every text beat the render recorded."""
    out: list[tuple[str, str]] = []
    for note in asset.notes:
        if note.startswith(TEXT):
            head, _, tag = note.removeprefix(TEXT).partition("|")
            out.append((head.strip(), tag.strip()))
    return out


def poster_checks(asset: Asset, recent: list[str]) -> tuple[list[str], list[str]]:
    """(problems, warnings) for the poster words of a motion-edit reel; none for other assets."""
    if asset.generator != MOTION_EDIT:
        return [], []
    problems: list[str] = []
    warnings: list[str] = []
    if f"{LOGO} no" in asset.notes:
        problems.append("the reel has no GHUMR logo in frame")
    beats = headlines_of(asset)
    if not beats:
        problems.append("the reel has no headline: pass catchy headline and tagline per scene")
    own = f"{asset.product_title} {asset.caption}"
    seen: list[str] = []
    for headline, tagline in beats:
        if reason := reel_copy.unsafe_reason(f"{headline} {tagline}", own):
            problems.append(f"the words {headline!r} on the reel contain {reason}")
        if not tagline:
            warnings.append(f"the headline {headline!r} has no tagline")
        if reel_copy.is_generic(headline):
            warnings.append(f"the headline {headline!r} is generic; make it catchier")
        warnings += reel_copy.limit_problems(headline, tagline)
        if headline in seen or (other := reel_copy.repeats(headline, recent)):
            same = headline if headline in seen else other
            warnings.append(f"the headline {headline!r} repeats {same!r}")
        seen.append(headline)
    warnings += [n.removeprefix(WARNING).strip() for n in asset.notes if n.startswith(WARNING)]
    return problems, list(dict.fromkeys(warnings))

"""Every word a Chiku reel makes public, read from the stored asset the approval is bound to.

One list for the phone (shortened) and the app (in full), so neither can leave out something the
other shows: each platform's caption as it is posted, the YouTube title, the first comments and
the story picture's words.
"""

from __future__ import annotations

from aos.app.marketing.youtube_post import YOUTUBE, details_for
from aos.domain.marketing.asset import FACEBOOK, INSTAGRAM, Asset

NAMES = {INSTAGRAM: "Instagram", FACEBOOK: "Facebook", YOUTUBE: "YouTube"}
Words = tuple[tuple[str, str], ...]


def _ordered(platforms: tuple[str, ...]) -> list[str]:
    """Instagram first: its caption is the one the phone card quotes."""
    return [p for p in NAMES if p in platforms]


def captions(asset: Asset, platforms: tuple[str, ...]) -> Words:
    """(heading, words) per platform, exactly as posted; platforms saying the same share one."""
    said: dict[str, list[str]] = {}
    for platform in _ordered(platforms):
        words = details_for(asset).description if platform == YOUTUBE else asset.text_for(platform)
        said.setdefault(words, []).append(NAMES[platform])
    return tuple((f"{' + '.join(names)} caption", words) for words, names in said.items())


def after_the_post(asset: Asset, platforms: tuple[str, ...]) -> Words:
    """What follows the captions: the YouTube title, the first comments, the story's words."""
    found: list[tuple[str, str]] = []
    if YOUTUBE in platforms:
        found.append(("YouTube title", details_for(asset).title))
    said: dict[str, list[str]] = {}
    for platform in _ordered(platforms):
        words = asset.followups.get(platform, "")
        if words:  # the link's own platform tag is the one difference that is not a different text
            said.setdefault(words.replace(f"utm_source={platform}", ""), []).append(platform)
    for same in said.values():
        names = " + ".join(NAMES[p] for p in same)
        found.append((f"First comment ({names})", asset.followups[same[0]]))
    story = [asset.followups.get(f"story_{part}", "") for part in ("name", "price", "sizes")]
    if story[0]:
        story[1] = f"\u20b9{story[1]}" if story[1] else ""
        found.append(("Story picture", " \u00b7 ".join(part for part in story if part)))
    return tuple(found)

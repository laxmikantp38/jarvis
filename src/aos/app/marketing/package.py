"""The content package around a piece of creative: its version, its link, and its fields.

Two rules live here in code rather than in a prompt. The link follows the post's brand:
one product links to that product, several to the category page they share on the same
site, else the brand's home page - never the other brand's domain. And the content version
is a digest over every package field plus the media, so any edit is a new version.
"""

from __future__ import annotations

import hashlib
import urllib.parse
from collections.abc import Mapping, Sequence
from datetime import datetime, time, timedelta
from pathlib import Path

from aos.domain.marketing.asset import FACEBOOK, FORMATS, INSTAGRAM, Asset
from aos.ports.media import Product

PLATFORM_NAMES = {
    "instagram": INSTAGRAM,
    "ig": INSTAGRAM,
    "facebook": FACEBOOK,
    "fb": FACEBOOK,
}
MISSING = "missing"
STORY_LINK_CHARS = 38
"""A story's visible link is cut to this many characters, so it stays one line."""


def file_sha(path: Path) -> str:
    if not path.is_file():
        return MISSING
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def media_sha(root: Path, asset: Asset) -> str:
    """The main file's sha and any carousel slides', in order, joined the way publishing keys
    its rows, so QA, the approval and the publication all name the same version."""
    return "+".join(file_sha(root / f) for f in (asset.path, *asset.slides))


def version_of(root: Path, asset: Asset) -> str:
    return asset.version(media_sha(root, asset))


# --- the link rule -------------------------------------------------------------------------


def host_of(url: str) -> str:
    """'https://www.Bazaar.ghumr.in/x' -> 'bazaar.ghumr.in'."""
    if "://" not in url:
        url = f"https://{url}"
    host = urllib.parse.urlsplit(url.strip()).hostname or ""
    return host.lower().removeprefix("www.")


def home_of(site: str) -> str:
    """The brand's home page from its configured site."""
    if "://" not in site:
        site = f"https://{site}"
    parts = urllib.parse.urlsplit(site.strip())
    return f"{parts.scheme or 'https'}://{parts.netloc}"


def on_brand(link: str, site: str) -> bool:
    """The link is on the brand's own site host, exactly: Bazaar never links to ghumr.in."""
    return bool(link.strip()) and host_of(link) == host_of(site)


def link_for(products: Sequence[Product], site: str) -> str:
    """One product: its page. Several: the category page they share. Else the brand's home."""
    home = home_of(site)
    own = [p for p in products if on_brand(p.url, site)]
    if not own:
        return home
    if len({p.url for p in own}) == 1:
        return own[0].url
    categories = {p.category_url for p in own}
    shared = next(iter(categories)) if len(categories) == 1 else ""
    return shared if on_brand(shared, site) else home


def story_cta(link: str, site: str) -> str:
    """The link a story shows on the image, short: 'Shop at bazaar.ghumr.in/category/x'."""
    target = link if on_brand(link, site) else home_of(site)
    parts = urllib.parse.urlsplit(target)
    shown = host_of(target) + parts.path.rstrip("/")
    if len(shown) > STORY_LINK_CHARS:
        shown = shown[: STORY_LINK_CHARS - 1] + "…"
    return f"Shop at {shown}"


# --- package fields from the manager's tool inputs ---------------------------------------------


def platforms_in(text: str) -> tuple[str, ...]:
    """'instagram, fb' -> ('instagram', 'facebook'); anything else is a mistake, said."""
    found: list[str] = []
    for word in text.replace("/", ",").replace("&", ",").split(","):
        name = word.strip().lower()
        if not name:
            continue
        if name in {"both", "all"}:
            found += [INSTAGRAM, FACEBOOK]
            continue
        if name not in PLATFORM_NAMES:
            msg = f"unknown platform {word.strip()!r}; use instagram, facebook or both"
            raise ValueError(msg)
        found.append(PLATFORM_NAMES[name])
    return tuple(dict.fromkeys(found))


def hashtags_in(text: str) -> tuple[str, ...]:
    words = text.replace(",", " ").split()
    tags = [w if w.startswith("#") else f"#{w}" for w in words if w.strip("#")]
    return tuple(dict.fromkeys(tags))


def proposed_in(text: str, now: datetime) -> str:
    """'19:00' (today, or tomorrow once past) or an ISO time -> ISO local; empty stays empty."""
    raw = text.strip()
    if not raw:
        return ""
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        try:
            at = time.fromisoformat(raw)
        except ValueError as bad:
            msg = f"proposed_time must be HH:MM or an ISO date and time, not {raw!r}"
            raise ValueError(msg) from bad
        moment = datetime.combine(now.date(), at)
        if moment <= now.replace(tzinfo=None):
            moment += timedelta(days=1)
    return moment.replace(second=0, microsecond=0).isoformat(timespec="minutes")


PACKAGE_INPUTS = (
    "campaign",
    "ig_caption",
    "fb_caption",
    "hashtags",
    "cta",
    "link",
    "platforms",
    "proposed_time",
    "format",
)


def package_changes(inputs: Mapping[str, str], site: str, now: datetime) -> dict[str, object]:
    """The package fields a tool call sets, checked: an off-brand link or format is refused."""
    changes: dict[str, object] = {}
    for name in ("campaign", "ig_caption", "fb_caption", "cta"):
        if name in inputs:
            changes[name] = inputs[name].strip()
    if "hashtags" in inputs:
        changes["hashtags"] = hashtags_in(inputs["hashtags"])
    if "platforms" in inputs:
        changes["platforms"] = platforms_in(inputs["platforms"])
    if "proposed_time" in inputs:
        changes["proposed_time"] = proposed_in(inputs["proposed_time"], now)
    if inputs.get("format", "").strip():
        fmt = inputs["format"].strip().lower()
        if fmt not in FORMATS:
            msg = f"format must be one of {', '.join(FORMATS)}"
            raise ValueError(msg)
        changes["format"] = fmt
    if inputs.get("link", "").strip():
        link = inputs["link"].strip()
        if not on_brand(link, site):
            msg = f"the link must be on this brand's own site ({host_of(site)}), not {link}"
            raise ValueError(msg)
        changes["link"] = link
    return changes

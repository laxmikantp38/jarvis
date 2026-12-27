"""The approval card he gets on Telegram for a post: the real media, every word, and buttons.

Each button sends words the intake reads as a real action (`post <approval id> <verb>`), so a
tap and a typed reply do the same thing. The card shows the brand and the accounts it lands
on (two brands may share one page), the mode (a TEST card says nothing goes public), the QA
result and the version the approval is bound to.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aos.app.marketing.chiku.card import Facts, facts_from_notes
from aos.app.marketing.chiku.card import card_html as chiku_card
from aos.app.marketing.chiku.words import after_the_post, captions
from aos.app.marketing.package import version_of
from aos.app.marketing.post_card_text import CardFacts, card_html
from aos.app.marketing.studio import Studio
from aos.app.marketing.youtube_post import YOUTUBE, approve_row, thumbnail_of, youtube_rows
from aos.domain.execution.approval import Request
from aos.domain.execution.brief import EXTRA_MARK
from aos.domain.marketing.asset import FACEBOOK, INSTAGRAM, Asset
from aos.domain.marketing.qa import QaResult

TOOL = "marketing.publish"
POST = "post"
Rows = tuple[tuple[tuple[str, str], ...], ...]
STICKER_NOTE = "Link sticker: add by hand in the Instagram app → {link}"
"""Meta's API cannot add a link sticker to a story, so he adds it himself; the card says so."""
_NAMES = {INSTAGRAM: "Instagram", FACEBOOK: "Facebook", YOUTUBE: "YouTube"}


@dataclass(frozen=True, slots=True)
class Card:
    text: str
    media: tuple[Path, ...]
    rows: Rows


def asset_of(request: Request) -> str:
    """The asset id a publish request is for (its target, before any extra note)."""
    return request.target.split(EXTRA_MARK)[0].strip()


def approved_platforms(request: Request) -> tuple[str, ...]:
    """The platforms the card offered, read from the pinned snapshot on the request."""
    for line in request.consequences.splitlines():
        stripped = line.strip()
        if stripped.startswith("platform:"):
            named = stripped.removeprefix("platform:").split(",")
            return tuple(p.strip() for p in named if p.strip() and p.strip() != "none")
    return ()


def post_rows(approval_id: str, *, story: bool, platforms: tuple[str, ...] = ()) -> Rows:
    tap = f"{POST} {approval_id}"
    if YOUTUBE in platforms and not story:
        first: tuple[tuple[str, str], ...] = approve_row(tap, platforms)
    elif story:
        first = (
            ("Publish story (Instagram)", f"{tap} ig"),
            ("Published, I'll add the sticker", f"{tap} sticker"),
        )
    else:
        first = (("Approve both", f"{tap} both"),)
        first += (("Instagram only", f"{tap} ig"), ("Facebook only", f"{tap} fb"))
    return (
        first,
        (("Edit", f"{tap} edit"), ("Regenerate creative", f"{tap} regen")),
        (("Schedule", f"{tap} schedule"), ("Reject", f"{tap} reject")),
    )


def schedule_rows(reference: str, now: datetime, zone: ZoneInfo, verb: str = POST) -> Rows:
    """Today 7 pm (while it is still ahead), tomorrow 11 am and 7 pm."""
    local = now.astimezone(zone)
    today, tomorrow = local.date(), local.date() + timedelta(days=1)
    options = [
        ("Today 7 pm", datetime(today.year, today.month, today.day, 19, tzinfo=zone)),
        ("Tomorrow 11 am", datetime(tomorrow.year, tomorrow.month, tomorrow.day, 11, tzinfo=zone)),
        ("Tomorrow 7 pm", datetime(tomorrow.year, tomorrow.month, tomorrow.day, 19, tzinfo=zone)),
    ]
    ahead = [(label, at) for label, at in options if at > local + timedelta(minutes=5)]
    return (tuple((label, f"{verb} {reference} at {at:%Y%m%d%H%M}") for label, at in ahead),)


@dataclass
class Cards:
    """Builds the card for a pending publish request."""

    studio: Studio
    qa_of: Callable[[Asset], QaResult | None]
    zone: ZoneInfo

    def for_request(self, request: Request) -> Card | None:
        if request.tool != TOOL:
            return None
        asset = self.studio.assets.get(asset_of(request))
        if asset is None:
            return None
        media = tuple(self.studio.root / f for f in (asset.path, *asset.slides))
        platforms = approved_platforms(request) or asset.platforms
        if YOUTUBE in platforms:
            media += thumbnail_of(asset, self.studio.root)
        rows = post_rows(request.id, story=asset.is_story, platforms=platforms)
        return Card(self.text(asset, request), media, rows)

    def text(self, asset: Asset, request: Request) -> str:
        """The card in Telegram HTML: title first, then one section per thing to read."""
        brand = self.studio.brands.get(asset.brand)
        name = brand.kit.name if brand else asset.brand
        platforms = approved_platforms(request) or asset.platforms
        if asset.made_by == "chiku":  # a reel from the bridge: the short card
            return self._chiku_text(asset, request, platforms)
        result = self.qa_of(asset)
        version = version_of(self.studio.root, asset)[:8]
        facts = CardFacts(
            brand=name,
            title=asset.title or asset.product_title or "Untitled post",
            accounts=self._accounts(asset.brand, platforms),
            live=self.studio.publish_mode(asset.brand) == "live",
            when=self._when(asset.proposed_time),
            qa_passed=bool(result and result.passed),
            captions=self._captions(asset, platforms),
            hashtags=asset.hashtags,
            link=asset.link or asset.product_url,
            cta=asset.cta,
            youtube=youtube_rows(asset) if YOUTUBE in platforms else (),
            footer=(
                f"Campaign: {asset.campaign or '-'} · {asset.post_format} · "
                f"version {version} · approval {request.id} · open 24 h"
            ),
            note="\n".join(part for part in (
                STICKER_NOTE.format(link=asset.link or "-") if asset.is_story else "",
                *(n for n in asset.notes if n.startswith(("Music:", "Made with Muse"))),
            ) if part),
        )
        return card_html(facts)

    def _chiku_text(self, asset: Asset, request: Request, platforms: tuple[str, ...]) -> str:
        found, price, sizes, music, why = facts_from_notes(asset.notes)
        shown = platforms or (INSTAGRAM,)
        first, *others = captions(asset, shown)
        return chiku_card(Facts(
            name=found or asset.product_title, price=price, sizes=sizes,
            caption=first[1], accounts=self._accounts(asset.brand, platforms),
            music=music, why=why, live=self.studio.publish_mode(asset.brand) == "live",
            approval_id=request.id, version=version_of(self.studio.root, asset)[:8],
            more=(*others, *after_the_post(asset, shown)),
        ))

    def _captions(self, asset: Asset, platforms: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
        if asset.is_story:
            return ()
        shown = [p for p in (INSTAGRAM, FACEBOOK) if p in platforms or not platforms]
        words = {p: asset.caption_for(p) for p in shown}
        if len(shown) > 1 and len(set(words.values())) == 1:
            return (("📝 Caption (Instagram & Facebook)", words[shown[0]]),)
        icons = {INSTAGRAM: "📸", FACEBOOK: "📘"}
        return tuple((f"{icons[p]} {_NAMES[p]} caption", words[p]) for p in shown)

    def _accounts(self, brand: str, platforms: tuple[str, ...]) -> str:
        guard = self.studio.guard
        found = [
            f"{_NAMES.get(p, p)} {guard.account(brand, p) if guard else ''}".strip()
            for p in platforms
        ]
        return " / ".join(found) or "no account"

    def _when(self, proposed: str) -> str:
        if not proposed:
            return "as soon as approved"
        try:
            moment = datetime.fromisoformat(proposed)
        except ValueError:
            return proposed
        return f"{moment:%a %d %b %H:%M}"

"""A brief: what the growth lead asks Chiku (the Muse agent) to make, and the rules it must follow.

Pure data and checks, no files, no clock. One brief is one reel to make; a revision is the same
brief again (same `brief_id`) with the lead's feedback, under a new `job_id` so the inbox folder
of the first reel is left alone. Chiku returns the reel with `job_id` set to the brief's `job_id`.
The rules come from `assets/chiku-knowledge-pack/LESSONS-FROM-PAST-REELS.md`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

SHOP_HOSTS = ("ghumr.in", "www.ghumr.in")
MAX_REVISIONS = 2
"""Revisions after the first reel; a third reel goes to the owner as it is."""
EXPIRES_HOURS = 6
MIN_SECONDS = 14
MAX_SECONDS = 24
BEATS = ("hook", "craft_detail", "movement", "hero_return")

DO_RULES = (
    "One colourway in every frame (the one named in this brief).",
    "First frame: one clean product photo or a full-length drape; never a collage or grid.",
    "Four beats in order: hook, craft detail, movement, hero return; use the shot list.",
    f"Length {MIN_SECONDS} to {MAX_SECONDS} seconds, vertical 9:16, muted (music is added later).",
    "Every frame shows the real product from the product page, same colour and embroidery.",
    "On-screen text only if short and intentional, kept off the face and off the garment.",
    "Captions, if you send them: warm Hinglish in Roman letters, 3 to 5 hashtags.",
)
DONT_RULES = (
    "No prices, discounts, offers, COD or urgency anywhere in the creative.",
    'Never write "UGC" or "AI" in the frame or the caption.',
    "No collage or grid as the first frame; no second colourway; no other product's photo.",
    "No end card: the studio adds the GHUMR end card as the last frame.",
    "No paid generator or anything that costs money: if the brief needs one, stop and say so.",
    "Never present the reel as a real customer's video or put words in a real person's mouth.",
)

_PAID = re.compile(
    r"\b(higgsfield|veo\d*|runway|kling|sora|midjourney|pika|luma|fal\.ai|heygen|paid|sponsored|boost(?:ed)?|ads?)\b",
    re.IGNORECASE,
)
_MARKED = re.compile(r"\b(UGC|AI)\b|\bA\.I\.", re.IGNORECASE)
_PRICE = re.compile(
    r"₹|\brs\.?\s*\d|\binr\b|\bprice\b|\bcost\b|\brupees?\b|\b\d{3,}\s*/-", re.IGNORECASE
)
_URGENCY = re.compile(
    r"\b(hurry|last chance|limited (?:stock|time|edition)|only today|ends (?:today|soon|tonight)|"
    r"selling fast|few left|while stocks? last|grab (?:it )?now|don'?t miss|running out|"
    r"stock (?:is )?(?:low|running)|going fast)\b",
    re.IGNORECASE,
)
_MANY_COLOURS = re.compile(r"[,/&+]|\band\b|\bor\b|\bwith\b|\bplus\b", re.IGNORECASE)
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
BRIEF_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,80}$")


class BriefRefused(ValueError):
    """The brief cannot be made as asked; the message says why, in plain words."""


@dataclass(frozen=True)
class Beat:
    name: str
    show: str


@dataclass(frozen=True)
class Brief:
    brief_id: str
    job_id: str
    revision: int
    product: dict[str, Any]
    angle: str
    beats: tuple[Beat, ...]
    mood: str
    music_type: str
    caption_direction: str
    feedback: str = ""
    do: tuple[str, ...] = field(default=DO_RULES)
    dont: tuple[str, ...] = field(default=DONT_RULES)

    def to_dict(self) -> dict[str, Any]:
        return {
            "brief_id": self.brief_id,
            "job_id": self.job_id,
            "revision": self.revision,
            "brand": "ghumr",
            "product": self.product,
            "angle": self.angle,
            "shot_list": [{"beat": b.name, "show": b.show} for b in self.beats],
            "length_seconds": {"min": MIN_SECONDS, "max": MAX_SECONDS},
            "format": "vertical 9:16, muted MP4, no logo, no end card, top 10% free of text",
            "mood": self.mood,
            "music": {"type": self.music_type, "mood": self.mood},
            "caption_direction": self.caption_direction,
            "do": list(self.do),
            "dont": list(self.dont),
            "feedback": self.feedback,
            "return_with": {"job_id": self.job_id, "note": "send the reel with this exact job_id"},
        }

    def revised(self, job_id: str, feedback: str) -> Brief:
        clean = _clean(feedback, "feedback", 600)
        _no_paid(clean)
        return Brief(
            self.brief_id,
            job_id,
            self.revision + 1,
            self.product,
            self.angle,
            self.beats,
            self.mood,
            self.music_type,
            self.caption_direction,
            clean,
            self.do,
            self.dont,
        )


def _clean(text: object, what: str, limit: int) -> str:
    value = " ".join(str(text or "").split())
    if not value:
        raise BriefRefused(f"{what} is required")
    if len(value) > limit:
        raise BriefRefused(f"{what} is too long (over {limit} characters)")
    return value


def _no_paid(*texts: str) -> None:
    for text in texts:
        found = _PAID.search(text)
        if found:
            raise BriefRefused(
                f"'{found.group(0)}' would need a paid generator or ad; Chiku only makes "
                "free reels, so this brief is refused"
            )


def _creative(what: str, text: str, claims: Callable[[str], str]) -> str:
    """Words that end up in the creative: no price, urgency, claims, 'UGC' or 'AI'."""
    for pattern, why in (
        (_PRICE, "a price"),
        (_URGENCY, "urgency"),
        (_MARKED, 'the words "UGC" or "AI"'),
    ):
        if pattern.search(text):
            raise BriefRefused(f"{what} mentions {why}, which is never in the creative")
    claim = claims(text)
    if claim:
        raise BriefRefused(f"{what} claims {claim}, which GHUMR does not offer")
    if _DEVANAGARI.search(text):
        raise BriefRefused(f"{what} must be in Roman letters (Devanagari shows as boxes)")
    return text


def build(  # noqa: PLR0913 - the fields of one brief
    brief_id: str,
    *,
    name: str,
    url: str,
    price_inr: str,
    sizes: str,
    colourway: str,
    angle: str,
    shots: dict[str, str],
    mood: str,
    music_type: str,
    caption_direction: str,
    claims: Callable[[str], str] = lambda _text: "",
) -> Brief:
    """`claims` is the shared forbidden-claims check (COD, discount, sale...), passed in."""
    if not BRIEF_ID.fullmatch(brief_id):
        raise BriefRefused("brief id is not valid")
    host = urlparse(url.strip()).hostname
    if host not in SHOP_HOSTS:
        raise BriefRefused("product_url must be a ghumr.in product page")
    try:
        price = round(float(str(price_inr).replace(",", "")))
    except ValueError:
        price = 0
    if price <= 0:
        raise BriefRefused("price_inr must be a positive amount in rupees")
    size_list = [s.strip().upper() for s in str(sizes).split(",") if s.strip()]
    if not size_list:
        raise BriefRefused("sizes is required (comma separated, from the product page)")
    colour = _clean(colourway, "colourway", 60)
    if _MANY_COLOURS.search(colour):
        raise BriefRefused("colourway must be ONE colourway, not a mix")
    title = _clean(name, "product name", 120)
    texts = {
        "angle": _clean(angle, "angle", 160),
        "mood": _clean(mood, "mood", 80),
        "music_type": _clean(music_type, "music type", 80),
        "caption_direction": _clean(caption_direction, "caption direction", 300),
    }
    beats: list[Beat] = []
    for beat in BEATS:
        beats.append(Beat(beat, _clean(shots.get(beat, ""), f"the {beat} shot", 240)))
    _no_paid(title, *texts.values(), *(b.show for b in beats))
    for key, value in texts.items():
        if key != "music_type":
            _creative(key.replace("_", " "), value, claims)
    for b in beats:
        _creative(f"the {b.name} shot", b.show, claims)
    product = {
        "name": title,
        "url": url.strip(),
        "price_inr": price,
        "sizes": size_list,
        "colourway": colour,
    }
    return Brief(
        brief_id,
        brief_id,
        1,
        product,
        texts["angle"],
        tuple(beats),
        texts["mood"],
        texts["music_type"],
        texts["caption_direction"],
    )

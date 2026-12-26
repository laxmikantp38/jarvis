"""The first comment under every published reel: catchy, exact, never a claim GHUMR does not make.

Chiku may send `first_comment` in job.json. Without one a template is chosen, rotating
deterministically by job id, and filled with the exact product name, price, sizes and a link
carrying this platform's UTM tags. The finished words go through the claims check; a comment that
fails it is not posted and says why.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from aos.app.marketing.chiku.card import format_inr
from aos.app.marketing.chiku.claims import forbidden_claim
from aos.app.marketing.chiku.jobspec import SITE_HOSTS, Spec

TEMPLATES = (
    "POV: your festive look just found you \u2728 {product} \u2014 \u20b9{price} | {sizes}\n"
    "Shop here \U0001f449 {link}\n"
    "Comment LINK and we\u2019ll help you pick your size \U0001f48c",
    "Stop scrolling, start twirling \U0001f483 {product} at \u20b9{price} ({sizes})\n"
    "Tap to shop \U0001f449 {link}",
    "Maroon + teal = festive magic \u2764\ufe0f\U0001f499 "
    "{product} \u2014 \u20b9{price} | {sizes}\n"
    "Order yours \U0001f449 {link}",
    "Your next celebration outfit is here \u2728 {product} \u20b9{price} | {sizes}\n"
    "Shop at GHUMR \U0001f449 {link}",
)
PLATFORM_SOURCES = ("instagram", "facebook", "youtube")
_URL = re.compile(r"https?://[^\s)>\]]+")


@dataclass(frozen=True)
class Comment:
    text: str
    link: str
    blocked: str = ""
    """Why it must not be posted (a claim GHUMR does not make); empty when it may go."""


def utm_link(url: str, platform: str, job_id: str) -> str:
    """The product link with this platform's UTM tags, any earlier utm_* tags replaced."""
    parts = urlsplit(url)
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith("utm_")]
    kept += [("utm_source", platform), ("utm_medium", "reel"), ("utm_campaign", job_id)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept, safe="/"),
                       parts.fragment))


def template_for(job_id: str) -> str:
    index = hashlib.sha256(job_id.encode()).digest()[0] % len(TEMPLATES)
    return TEMPLATES[index]


def comment_for(spec: Spec, platform: str) -> Comment:
    """The comment for one platform: Chiku's own words (UTM fixed up) or a template."""
    link = utm_link(spec.product_url, platform, spec.job_id)
    if spec.first_comment:
        text = _chiku_words(spec.first_comment, link, platform, spec.job_id)
    else:
        text = _filled(template_for(spec.job_id), spec, link)
    return Comment(text, link, forbidden_claim(text) and
                   f"the comment claims {forbidden_claim(text)}, which GHUMR does not offer")


def _filled(template: str, spec: Spec, link: str) -> str:
    text = template.format(product=spec.name, price=format_inr(spec.price),
                           sizes=spec.sizes or "", link=link)
    if not spec.sizes:  # no sizes sent: no empty "| " or "()" left behind
        text = text.replace(" | \n", "\n").replace(" ()", "").replace(" | ", " ")
    return text


def _chiku_words(words: str, link: str, platform: str, job_id: str) -> str:
    if "{link}" in words:
        return words.replace("{link}", link)
    found = [u for u in _URL.findall(words) if urlsplit(u.rstrip(".,")).hostname in SITE_HOSTS]
    if found:
        text = words
        for url in found:
            text = text.replace(url, utm_link(url.rstrip(".,"), platform, job_id))
        return text
    return f"{words}\n\U0001f449 {link}"

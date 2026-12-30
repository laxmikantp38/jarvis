"""What each member studies in free time: their own field, and what it is for.

The order is the order of turns. `query` holds general words only: it goes to public feeds.
"""

from __future__ import annotations

from dataclasses import dataclass

CHIEF = "chief"
SHOP, HOME = "ghumr", "personal"
_SHOP = "GHUMR, a small Indian ethnic wear shop online, with little money (paid ads stay off): "


@dataclass(frozen=True, slots=True)
class Field:
    aim: str
    subjects: tuple[tuple[str, str], ...]
    """(subject, query)"""
    project: str = SHOP
    """Whose memory the lessons go into."""
    sources: tuple[str, ...] = ()
    """The feeds that write about this field (adapters/web/market_watch.py)."""


_MARKETING = (
    ("how Indian ethnic wear brands grow with Reels", "ethnic wear brand instagram reels india"),
    ("small fashion brands that grew without paid ads", "fashion brand organic growth case study"),
    ("creators and customers' own videos (UGC)", "UGC creator marketing fashion brand"),
    (
        "hooks and formats that hold attention in short video",
        "short video hooks reels shorts trend",
    ),
    ("festive and wedding season campaigns", "festive wedding campaign ethnic fashion"),
    ("turning visitors into buyers in a small online shop", "ecommerce conversion product page"),
    ("WhatsApp and email that bring customers back", "whatsapp email marketing repeat customers"),
    ("being found: Google, Pinterest and AI answers", "seo pinterest ai search fashion store"),
    ("offers, bundles and trust without deep discounts", "bundles loyalty trust d2c fashion"),
    ("a campaign everybody talked about, and why", "viral marketing campaign india brand"),
)

FIELDS: dict[str, Field] = {
    CHIEF: Field(_SHOP + "how it is marketed as a whole.", _MARKETING),
    "growth": Field(
        _SHOP + "more visitors who buy, and buyers who come back.",
        (
            ("why shoppers leave at checkout and what fixed it", "checkout abandonment ecommerce"),
            ("small shops that raised their conversion rate", "conversion rate ecommerce test"),
            ("being found in Google without ads", "seo ecommerce product category pages"),
            ("being named in AI answers", "ai search visibility brands"),
            ("getting a second order from a first buyer", "customer retention repeat purchase"),
            ("prices, offers and free shipping limits", "pricing offers free shipping threshold"),
        ),
        sources=("Practical Ecommerce", "Search Engine Journal", "Nielsen Norman"),
    ),
    "manager": Field(
        _SHOP + "its posts and pages on Instagram, Facebook and YouTube.",
        (
            ("captions and first lines people stop for", "instagram caption hooks engagement"),
            ("carousels and formats that get saved and shared", "instagram carousel saves shares"),
            ("how brands answer comments and messages", "social media community comments brand"),
            ("when and how often to post", "best time to post instagram frequency"),
            ("festive content calendars", "festive content calendar social media india"),
            ("working with small creators", "micro influencer collaboration fashion"),
        ),
        sources=("Buffer", "Metricool", "Social Media Today"),
    ),
    "producer": Field(
        _SHOP + "its reels and UGC videos, made without paid generators.",
        (
            ("the first three seconds of a reel", "video hook first seconds reels"),
            ("editing rhythm, cuts and music", "video editing short form pacing music"),
            ("UGC videos that look real and sell", "ugc video ads examples creators"),
            ("showing fabric and fit on a phone screen", "fashion product video fabric fit"),
            ("text on video that is read", "captions text overlay short video"),
            ("YouTube Shorts that keep viewers", "youtube shorts retention views"),
        ),
        sources=("Buffer", "Metricool", "Social Media Today"),
    ),
    "engineer": Field(
        _SHOP + "a faster, safer and easier website.",
        (
            ("faster product pages on a phone", "web performance core web vitals images"),
            ("search and filters that help shoppers", "ecommerce search filters ux"),
            ("keeping a small shop's site safe", "web security ecommerce vulnerabilities"),
            ("structured data for products", "structured data product schema search"),
            ("forms and checkout that are easy to fill", "checkout form usability mobile"),
            ("accessible pages", "accessibility web design contrast keyboard"),
        ),
        sources=("web.dev", "Smashing Magazine", "Practical Ecommerce"),
    ),
    "qa": Field(
        _SHOP + "nothing broken reaches a customer.",
        (
            ("faults that cost online shops orders", "ecommerce website errors lost sales"),
            ("testing a checkout and payments", "testing checkout payment automation"),
            ("tests that stay reliable", "flaky tests reliable test automation"),
            ("checking pages on many phones", "mobile usability testing devices"),
            ("what customers complain about online", "customer complaints online shopping returns"),
        ),
        sources=("Google Testing", "Nielsen Norman", "Practical Ecommerce"),
    ),
    "assistant": Field(
        "the owner's own day: a founder who works at night, runs several businesses alone and "
        "wants health, sleep and time.",
        (
            ("a founder's day that leaves time to think", "founder daily routine time management"),
            ("sleep and energy with late work", "sleep energy habits work"),
            ("habits that last", "habits routine small steps"),
            ("fewer messages and decisions", "productivity fewer notifications email focus"),
            ("planning a week in ten minutes", "weekly planning review productivity"),
        ),
        HOME,
        ("Zapier", "James Clear"),
    ),
}

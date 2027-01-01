"""Articles worth reading, found by hand: what others really did, and what came of it.

The feeds carry this week's news; a good case is often older. Each was opened and read by the
page reader on 2026-12-31. `learning.market` shows a member the next ones they have not seen.
"""

from __future__ import annotations

from collections.abc import Container

from aos.app.growth.learning import Item

AT_ONCE = 3
_SAMOSA = "https://www.socialsamosa.com/"

READING: dict[str, tuple[Item, ...]] = {
    "chief": (
        Item(
            "How Suta tells saree stories and uses its customers' own photos",
            _SAMOSA + "2023/08/suta-marketing-strategy",
            "Social Samosa",
        ),
        Item(
            "How the Suta sisters built a saree brand around its community",
            "https://www.shopify.com/blog/suta-social-impact",
            "Shopify",
        ),
        Item(
            "How Zouk changed its social media from contemporary to desi",
            _SAMOSA + "social-media-strategy/"
            "contemporary-to-desi-how-zouk-changed-social-media-10472393",
            "Social Samosa",
        ),
        Item(
            "The Souled Store: social media that keeps customers",
            _SAMOSA + "2021/06/the-souled-store-social-media-strategy",
            "Social Samosa",
        ),
    ),
    "growth": (
        Item(
            "Why people leave a cart, with the share of each reason",
            "https://baymard.com/blog/cart-abandonment-rate",
            "Baymard",
        ),
        Item(
            "How to lose fewer shoppers at checkout",
            "https://baymard.com/learn/reduce-cart-abandonment",
            "Baymard",
        ),
        Item(
            "How Dakshina Store brought down parcels that come back",
            "https://razorpay.com/blog/dakshina-store-brings-down-its-rto-rate/",
            "Razorpay",
        ),
        Item(
            "StyleSplash: a fashion shop that sells and answers on WhatsApp",
            "https://whatsappbusiness.com/blog/stylesplash-interview/",
            "WhatsApp Business",
        ),
        Item(
            "Reen Naturals: reminders to shoppers who left",
            "https://whatsappbusiness.com/resources/success-stories/reen-naturals/",
            "WhatsApp Business",
        ),
    ),
    "manager": (
        Item(
            "How The Indian Ethnic Co. sells sarees with dance reels",
            _SAMOSA + "2021/08/the-indian-ethnic-co-reels-strategy-lekhinee-desai-interview",
            "Social Samosa",
        ),
        Item(
            "How Instagram decides who sees a post",
            "https://blog.hootsuite.com/instagram-algorithm/",
            "Hootsuite",
        ),
        Item(
            "Zee v. Nykaa: which songs a brand may use in India",
            "https://www.intepat.com/blog/blog-zee-nykaa-music-copyright-instagram-india",
            "Intepat",
        ),
    ),
    "producer": (
        Item(
            "UGC for fashion brands: the formats and their numbers",
            "https://billo.app/blog/ugc-for-fashion-brands/",
            "Billo",
        ),
        Item(
            "What a UGC video that sells looks like",
            "https://useclip.com/what-a-ugc-video-that-converts-actually-looks-like",
            "Clip",
        ),
        Item(
            "The four parts of a UGC video",
            "https://www.gotolstoy.com/blog/how-to-structure-ugc-ads",
            "Tolstoy",
        ),
        Item(
            "What makes a reel reach new people",
            "https://later.com/blog/instagram-reels-algorithm/",
            "Later",
        ),
    ),
    "assistant": (
        Item(
            "A business beside a full-time job without burning out",
            "https://sidehustleschool.com/guides/balance-side-hustle-with-full-time-job/",
            "Side Hustle School",
        ),
        Item(
            "What a week of blocked-out calendar time changed",
            "https://www.atlassian.com/blog/distributed-work/calendar-redesign-experiment",
            "Atlassian",
        ),
        Item(
            "Tips for people who work at night",
            "https://hse.gov.uk/humanfactors/topics/shift-workers.htm",
            "HSE",
        ),
    ),
}


def unread(who: str, seen: Container[str]) -> list[Item]:
    """The next few for this member."""
    return [i for i in READING.get(who, ()) if i.link not in seen][:AT_ONCE]

"""What others in the trade do now, for every field of the team: the press, the news and YouTube.

Only public feeds that are offered for reading, and only read. Nothing about the owner or the shop
is sent: a search carries the general subject alone. A source that is down is left out.
"""

from __future__ import annotations

import html
import logging
import re
import urllib.parse
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import httpx

from aos.adapters.browser.youtube_search import search as find_videos
from aos.app.growth.learning import Item, ranked
from aos.ports.web import WebError

log = logging.getLogger(__name__)

FEEDS = {
    "ET BrandEquity": "https://brandequity.economictimes.indiatimes.com/rss/topstories",
    "ET BrandEquity Digital": "https://brandequity.economictimes.indiatimes.com/rss/digital",
    "Social Samosa": "https://www.socialsamosa.com/rss",
    "afaqs": "https://www.afaqs.com/rss",
    "MarkHub24": "https://markhub24.com/blog-feed.xml",
    "Metricool": "https://metricool.com/feed/",
    "Buffer": "https://buffer.com/resources/rss/",
    "Social Media Today": "https://www.socialmediatoday.com/feeds/news/",
    "Practical Ecommerce": "https://www.practicalecommerce.com/feed",
    "Search Engine Journal": "https://www.searchenginejournal.com/feed/",
    "web.dev": "https://web.dev/feed.xml",
    "Smashing Magazine": "https://www.smashingmagazine.com/feed/",
    "Google Testing": "https://testing.googleblog.com/feeds/posts/default",
    "Nielsen Norman": "https://www.nngroup.com/feed/rss/",
    "Zapier": "https://zapier.com/blog/feeds/latest/",
    "James Clear": "https://jamesclear.com/feed",
}
NEWS = "https://news.google.com/rss/search?hl=en-IN&gl=IN&ceid=IN:en&q="
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; feed-reader/1.0)"}
TIMEOUT_S = 15.0
ARTICLES, HEADLINES, VIDEOS = 14, 8, 6
MOST_BYTES = 3_000_000
_ITEM = re.compile(r"<(item|entry)\b.*?</\1>", re.DOTALL | re.IGNORECASE)
_TAGS = re.compile(r"<[^>]+>")


def _field(block: str, name: str) -> str:
    found = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, re.DOTALL | re.IGNORECASE)
    if found is None:
        return ""
    raw = found.group(1).replace("<![CDATA[", "").replace("]]>", "")
    return " ".join(html.unescape(_TAGS.sub(" ", html.unescape(raw))).split())


def items_in(feed: str, source: str) -> list[Item]:
    """The entries of an RSS or Atom feed, in its own order (newest first)."""
    items = []
    for match in _ITEM.finditer(feed[:MOST_BYTES]):
        block = match.group(0)
        link = _field(block, "link")
        if not link:  # Atom keeps it in an attribute
            href = re.search(r"<link\b[^>]*href=\"([^\"]+)\"", block)
            link = html.unescape(href.group(1)) if href else ""
        title = _field(block, "title")
        if title and link.startswith("https://"):
            about = _field(block, "description") or _field(block, "summary")
            items.append(Item(title, link, _field(block, "source") or source, about[:220]))
    return items


def _read(url: str) -> str:
    page = httpx.get(url, headers=HEADERS, timeout=TIMEOUT_S, follow_redirects=True)
    page.raise_for_status()
    return page.text


def _videos(query: str) -> list[Item]:
    return [
        Item(r.title, f"https://www.youtube.com/watch?v={r.video}", r.channel or "YouTube")
        for r in find_videos(query, "video")[:VIDEOS]
    ]


def market(
    query: str,
    read: Callable[[str], str] = _read,
    videos: Callable[[str], list[Item]] = _videos,
    prefer: tuple[str, ...] = (),
) -> dict[str, list[Item]]:
    """articles (readable), headlines (titles only) and videos about the subject."""

    def quietly(job: Callable[[], list[Item]], what: str) -> list[Item]:
        try:
            return job()
        except (httpx.HTTPError, ValueError) as failure:
            log.info("%s could not be read: %s", what, type(failure).__name__)
            return []

    def from_feed(url: str, name: str) -> list[Item]:
        return items_in(read(url), name)

    news = NEWS + urllib.parse.quote_plus(query)
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="market") as pool:
        feeds = [
            pool.submit(quietly, partial(from_feed, url, name), name) for name, url in FEEDS.items()
        ]
        told = pool.submit(quietly, lambda: items_in(read(news), "news")[:HEADLINES], "the news")
        seen = pool.submit(quietly, lambda: videos(query), "YouTube")
        articles = ranked([i for f in feeds for i in f.result()], query, prefer)[:ARTICLES]
        found = {"articles": articles, "headlines": told.result(), "videos": seen.result()}
    if not any(found.values()):
        raise WebError("none of the sources could be reached")
    return found

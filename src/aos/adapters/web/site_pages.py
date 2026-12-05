"""Which pages an audit visits, what it checks on them, and the totals it reports.

The crawl starts at the homepage and keeps a couple of slots for category and
product pages, so a 10-page audit sees the pages that sell, not just the nav.
Every value is measured; anything not checked (request cap, other host) is
counted as unchecked rather than guessed.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

from aos.adapters.web.site_parse import PageFacts, same_site
from aos.ports.web import WebError

HEAVY_BYTES = 300 * 1024
_PRODUCT = frozenset({"product", "products", "p", "item", "items"})
_CATEGORY = frozenset(
    {"collections", "collection", "category", "categories", "c", "shop", "catalog", "catalogue"}
)
# Never visited: nothing here logs in, fills a cart or touches an account.
_PRIVATE = frozenset(
    {"cart", "checkout", "account", "accounts", "login", "signin", "sign-in", "register",
     "signup", "sign-up", "logout", "admin", "api", "wishlist", "orders", "auth"}
)  # fmt: skip
_FILES = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".pdf", ".xml", ".zip",
          ".css", ".js", ".json", ".mp4", ".ico", ".txt")  # fmt: skip


class Answer(Protocol):
    @property
    def status(self) -> int: ...

    @property
    def headers(self) -> dict[str, str]: ...


class Asker(Protocol):
    @property
    def remaining(self) -> int: ...

    def ask(self, method: str, url: str) -> Answer: ...


class Rules(Protocol):
    def allows(self, url: str) -> bool: ...


def kind_of(url: str, in_nav: bool = False) -> str:
    segments = {s.lower() for s in urlsplit(url).path.split("/") if s}
    if segments & _PRODUCT:
        return "product"
    if segments & _CATEGORY:
        return "category"
    return "nav" if in_nav else "other"


def visitable(url: str) -> bool:
    """A plain page worth a request: no query string, not a file, not private."""
    parts = urlsplit(url)
    segments = {s.lower() for s in parts.path.split("/") if s}
    return not parts.query and not parts.path.lower().endswith(_FILES) and not segments & _PRIVATE


def _key(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.hostname}{parts.path.rstrip('/') or '/'}?{parts.query}".lower()


@dataclass
class Crawl:
    start: str
    host: str
    wanted: int
    pages: list[dict[str, object]] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    broken: list[dict[str, object]] = field(default_factory=list)
    links_checked: int = 0
    links_unchecked: int = 0
    links_unknown: int = 0
    _seen: set[str] = field(default_factory=set)
    _pools: dict[str, list[str]] = field(
        default_factory=lambda: {"product": [], "category": [], "nav": [], "other": []}
    )
    _sources: dict[str, list[str]] = field(default_factory=dict)
    _taken: Counter[str] = field(default_factory=Counter)

    def internal(self, url: str) -> bool:
        return same_site(urlsplit(url).hostname or "", self.host)

    def learn(self, page_url: str, facts: PageFacts) -> None:
        """Note every internal link the page carries and queue the ones worth visiting."""
        for link in facts.links:
            if not self.internal(link.url):
                continue
            sources = self._sources.setdefault(link.url, [])
            if page_url not in sources:
                sources.append(page_url)
            if visitable(link.url) and _key(link.url) not in self._seen:
                self._seen.add(_key(link.url))
                self._pools[kind_of(link.url, link.in_nav)].append(link.url)

    def record(self, page: dict[str, object]) -> None:
        self.pages.append(page)
        self._taken[str(page.get("kind", ""))] += 1
        for url in (page.get("url"), page.get("final_url")):
            if url:
                self._seen.add(_key(str(url)))

    def next_pick(self) -> tuple[str, str] | None:
        """The next page to visit and its kind: a couple of product and category pages first."""
        reserve = max(1, (self.wanted - 1) // 4)
        order = [
            k for k in ("product", "category") if self._taken[k] < reserve and self._pools[k]
        ] + ["nav", "category", "product", "other"]
        for kind in order:
            if self._pools[kind]:
                return self._pools[kind].pop(0), kind
        return None

    def check_links(self, net: Asker, robots: Rules, cap: int) -> None:
        fetched: dict[str, int] = {}
        for page in self.pages:
            status = page.get("status")
            for url in (page.get("url"), page.get("final_url")):
                if url and isinstance(status, int):
                    fetched[_key(str(url))] = status
            if isinstance(status, int) and status >= 400 and page.get("kind") != "home":  # noqa: PLR2004
                self._broken(str(page["url"]), status)
        waiting = [
            u for u in self._sources if visitable(u) and _key(u) not in fetched and u != self.start
        ]
        images = sum(len(_own_images(p, self)) for p in self.pages)
        quota = min(cap, len(waiting), max(net.remaining // 2, net.remaining - images))
        for url in waiting[:quota]:
            if not robots.allows(url):
                self.skipped.append(url)
                continue
            try:
                status = net.ask("HEAD", url).status
            except WebError:
                self.links_unknown += 1
                continue
            self.links_checked += 1
            if status in {405, 501}:  # HEAD not served: unknown, not broken
                self.links_unknown += 1
            elif status >= 400:  # noqa: PLR2004
                self._broken(url, status)
        self.links_unchecked = len(waiting) - quota

    def check_images(self, net: Asker, robots: Rules, per_page: int) -> None:
        sizes: dict[str, int | None] = {}
        for page in self.pages:
            own = _own_images(page, self)[:per_page]
            heavy: list[dict[str, object]] = []
            checked = 0
            for src in own:
                if src not in sizes:
                    if net.remaining <= 0 or not robots.allows(src):
                        continue
                    sizes[src] = _size(net, src)
                if (size := sizes[src]) is not None:
                    checked += 1
                    if size > HEAVY_BYTES:
                        heavy.append({"url": src, "kb": round(size / 1024)})
            page["img_checked"] = checked
            page["heavy_images"] = heavy

    def _broken(self, url: str, status: int) -> None:
        self.broken.append(
            {"url": url, "status": status, "linked_from": self._sources.get(url, [])}
        )


def _own_images(page: dict[str, object], crawl: Crawl) -> list[str]:
    facts = page.get("facts")
    if not isinstance(facts, PageFacts):
        return []
    return list(dict.fromkeys(i.src for i in facts.images if i.src and crawl.internal(i.src)))


def _size(net: Asker, url: str) -> int | None:
    try:
        reply = net.ask("HEAD", url)
    except WebError:
        return None
    length = reply.headers.get("content-length", "")
    return int(length) if reply.status == 200 and length.isdigit() else None  # noqa: PLR2004


def page_record(page: dict[str, object], host: str) -> dict[str, object]:
    """One row of the per-page table, JSON-ready."""
    keys = ("url", "final_url", "kind", "status", "redirects", "ms", "bytes", "error")
    record: dict[str, object] = {k: page[k] for k in keys if k in page}
    facts = page.get("facts")
    if not isinstance(facts, PageFacts):
        return record
    internal = sum(1 for link in facts.links if same_site(urlsplit(link.url).hostname or "", host))
    images = facts.images
    record.update(
        title=facts.title,
        title_len=None if facts.title is None else len(facts.title),
        description_len=None if facts.description is None else len(facts.description),
        canonical=facts.canonical,
        robots=facts.robots,
        h1=facts.h1,
        open_graph=facts.open_graph,
        twitter=facts.twitter,
        jsonld=facts.jsonld_types,
        jsonld_invalid=facts.jsonld_invalid,
        hreflang=facts.hreflang,
        viewport=facts.viewport is not None,
        images=len(images),
        img_no_alt=sum(1 for i in images if not i.has_alt),
        img_no_size=sum(1 for i in images if not i.has_size),
        img_next_gen=facts.next_gen_images(),
        img_optimised=facts.optimised_images(),
        img_other_host=sum(
            1 for i in images if i.src and not same_site(urlsplit(i.src).hostname or "", host)
        ),
        img_checked=page.get("img_checked", 0),
        heavy_images=page.get("heavy_images", []),
        links_internal=internal,
        links_external=len(facts.links) - internal,
        mixed_content=len(facts.insecure_resources),
        blocking_scripts=facts.blocking_scripts,
    )
    return record


def _count(records: list[dict[str, object]], test: Callable[[dict[str, object]], bool]) -> int:
    return len([r for r in records if "title_len" in r and test(r)])


def _number(record: dict[str, object], key: str) -> int:
    value = record.get(key)
    return value if isinstance(value, int) else 0


def items(record: dict[str, object], key: str) -> list[object]:
    """A list value of a record, or an empty list when it is absent or not a list."""
    value = record.get(key)
    return value if isinstance(value, list) else []


def _total(records: list[dict[str, object]], key: str) -> int:
    return sum(int(v) for r in records if isinstance(v := r.get(key), int))


def summarise(  # noqa: PLR0913, PLR0917 - one report, assembled from its parts
    crawl: Crawl,
    records: list[dict[str, object]],
    robots: bool | None,
    sitemap: dict[str, object],
    used: int,
    seconds: float,
) -> dict[str, object]:
    timed = [int(t) for r in records if isinstance(t := r.get("ms"), int)]
    sized = [int(b) for r in records if isinstance(b := r.get("bytes"), int) and "title_len" in r]
    products = [r for r in records if r.get("kind") == "product" and "title_len" in r]
    home = next((r for r in records if r.get("kind") == "home"), {})
    return {
        "site": crawl.host,
        "start_url": crawl.start,
        "pages_audited": len(records),
        "pages_measured": _count(records, lambda r: True),
        "requests_used": used,
        "seconds": round(seconds, 1),
        "robots_txt": robots,
        "sitemap_xml": sitemap.get("present"),
        "sitemap_urls": sitemap.get("urls"),
        "avg_response_ms": round(sum(timed) / len(timed)) if timed else None,
        "max_response_ms": max(timed) if timed else None,
        "avg_html_kb": round(sum(sized) / len(sized) / 1024) if sized else None,
        "missing_title": _count(records, lambda r: not r.get("title")),
        "missing_description": _count(records, lambda r: not r.get("description_len")),
        "missing_canonical": _count(records, lambda r: not r.get("canonical")),
        "missing_h1": _count(records, lambda r: r.get("h1") == 0),
        "multiple_h1": _count(records, lambda r: _number(r, "h1") > 1),
        "missing_open_graph": _count(records, lambda r: not r.get("open_graph")),
        "missing_viewport": _count(records, lambda r: not r.get("viewport")),
        "noindex_pages": _count(records, lambda r: "noindex" in str(r.get("robots") or "")),
        "product_pages": len(products),
        "product_pages_without_product_jsonld": len(
            [r for r in products if "Product" not in items(r, "jsonld")]
        ),
        "home_organization_jsonld": "Organization" in items(home, "jsonld")
        if "title_len" in home
        else None,
        "images": _total(records, "images"),
        "images_without_alt": _total(records, "img_no_alt"),
        "images_without_size": _total(records, "img_no_size"),
        "images_next_gen": _total(records, "img_next_gen") + _total(records, "img_optimised"),
        "images_size_checked": _total(records, "img_checked"),
        "heavy_images": len(
            {
                str(i.get("url"))
                for r in records
                for i in items(r, "heavy_images")
                if isinstance(i, dict)
            }
        ),
        "internal_links": _total(records, "links_internal"),
        "external_links": _total(records, "links_external"),
        "links_checked": crawl.links_checked,
        "links_not_checked": crawl.links_unchecked,
        "links_unknown": crawl.links_unknown,
        "broken_links": len(crawl.broken),
        "mixed_content": _total(records, "mixed_content"),
        "blocking_scripts": _total(records, "blocking_scripts"),
        "skipped_by_robots": crawl.skipped,
        "notes": crawl.notes,
    }

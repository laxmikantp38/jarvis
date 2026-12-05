"""Turning an audit's measurements into findings the owner can act on.

Each finding is one row: area, page, evidence (the measured value), what to
do, the expected benefit, the risk of doing it, effort (S/M/L) and priority
(1 is most urgent). Only measured values make a finding; anything the audit
could not check produces no finding at all.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from aos.adapters.web.site_pages import items

Record = dict[str, object]
SLOW_MS = 1500
VERY_SLOW_MS = 3000
BIG_HTML = 500 * 1024
TITLE_RANGE = (15, 60)
DESCRIPTION_RANGE = (50, 160)
MANY_BLOCKING = 3
MANY_REDIRECTS = 2
SHOWN = 3
FEW_IMAGES = 5


@dataclass(frozen=True, slots=True)
class _Rule:
    area: str
    priority: int
    effort: str
    recommendation: str
    benefit: str
    risk: str
    applies: Callable[[Record], str | None]
    """The evidence on one page, or None when the page is fine."""


def _int(record: Record, key: str) -> int:
    value = record.get(key)
    return value if isinstance(value, int) else 0


def _measured(record: Record) -> bool:
    return "title_len" in record


def _length(key: str, bounds: tuple[int, int], label: str) -> Callable[[Record], str | None]:
    def check(r: Record) -> str | None:
        size = r.get(key)
        if not _measured(r) or not isinstance(size, int) or size == 0:
            return None
        low, high = bounds
        return f"{label} is {size} characters" if not low <= size <= high else None

    return check


def _when(
    test: Callable[[Record], bool], evidence: Callable[[Record], str]
) -> Callable[[Record], str | None]:
    return lambda r: evidence(r) if _measured(r) and test(r) else None


_PAGE_RULES = (
    _Rule("seo", 1, "S", "Remove the noindex robots meta from this page if it should rank.",
          "The page can appear in Google again.", "Low, unless it was hidden on purpose.",
          _when(lambda r: "noindex" in str(r.get("robots") or ""),
                lambda r: f"robots meta is '{r.get('robots')}'")),
    _Rule("mobile", 1, "S", "Add <meta name=viewport content='width=device-width, "
          "initial-scale=1'>.", "Pages render properly on phones, where most buyers are.",
          "Low; check the layout on a phone after.",
          _when(lambda r: not r.get("viewport"), lambda r: "no viewport meta tag")),
    _Rule("seo", 1, "M", "Add Product JSON-LD (name, image, price, availability) to product "
          "pages.", "Eligible for price and stock rich results in Google.",
          "Low; validate with Google's Rich Results Test.",
          _when(lambda r: r.get("kind") == "product" and "Product" not in items(r, "jsonld"),
                lambda r: f"JSON-LD types: {', '.join(map(str, items(r, 'jsonld'))) or 'none'}")),
    _Rule("seo", 1, "S", "Give the page a unique <title>.", "Clearer search listings and tabs.",
          "Low.", _when(lambda r: not r.get("title"), lambda r: "no <title>")),
    _Rule("speed", 1, "M", "Cut server response time: cache the page or its data, check slow "
          "queries.", "Faster first load; fewer people leave before it shows.",
          "Medium; caching can show stale prices if done carelessly.",
          _when(lambda r: _int(r, "ms") > VERY_SLOW_MS, lambda r: f"responded in {r['ms']} ms")),
    _Rule("seo", 1, "S", "Load every resource over https.",
          "No blocked images or scripts, no browser security warning.", "Low.",
          _when(lambda r: _int(r, "mixed_content") > 0,
                lambda r: f"{r['mixed_content']} http:// resources on an https page")),
    _Rule("images", 2, "M", "Compress or resize these images (WebP/AVIF, at display size).",
          "Faster pages, especially on mobile data.", "Low; check the photos still look sharp.",
          _when(lambda r: bool(r.get("heavy_images")),
                lambda r: ", ".join(f"{urlsplit(str(i['url'])).path} {i['kb']} KB"
                                    for i in items(r, "heavy_images") if isinstance(i, dict)))),
    _Rule("seo", 2, "S", "Write a meta description (50-160 characters) that sells the page.",
          "Better click-through from search results.", "Low.",
          _when(lambda r: not r.get("description_len"), lambda r: "no meta description")),
    _Rule("seo", 2, "S", "Add a canonical link to the page's own clean URL.",
          "Stops duplicate URLs (filters, tracking) splitting the page's ranking.",
          "Low; a wrong canonical can de-index the page, so point it at itself.",
          _when(lambda r: not r.get("canonical"), lambda r: "no canonical link")),
    _Rule("structure", 2, "S", "Give the page exactly one <h1> naming what it is.",
          "Clearer page topic for search engines and screen readers.", "Low.",
          _when(lambda r: r.get("h1") == 0, lambda r: "no <h1>")),
    _Rule("speed", 2, "M", "Cut server response time (cache, fewer data calls).",
          "Faster first load.", "Medium; caching needs care with prices and stock.",
          _when(lambda r: SLOW_MS < _int(r, "ms") <= VERY_SLOW_MS,
                lambda r: f"responded in {r['ms']} ms")),
    _Rule("images", 2, "S", "Add alt text describing each product image.",
          "Image search traffic and accessibility.", "Low.",
          _when(lambda r: _int(r, "img_no_alt") > 0,
                lambda r: f"{r['img_no_alt']} of {r['images']} images have no alt")),
    _Rule("seo", 2, "S", "Add Open Graph tags (og:title, og:image, og:description).",
          "Proper previews when products are shared on WhatsApp and Instagram.", "Low.",
          _when(lambda r: not r.get("open_graph"), lambda r: "no og: tags")),
    _Rule("speed", 2, "M", "Trim the HTML: less inline data and markup per page.",
          "Faster load on slow connections.", "Medium; test the page after trimming.",
          _when(lambda r: _int(r, "bytes") > BIG_HTML,
                lambda r: f"HTML is {round(_int(r, 'bytes') / 1024)} KB")),
    _Rule("speed", 2, "S", "Mark head scripts async or defer.",
          "The page paints before the scripts finish.", "Low-medium; test script order.",
          _when(lambda r: _int(r, "blocking_scripts") >= MANY_BLOCKING,
                lambda r: f"{r['blocking_scripts']} render-blocking scripts in <head>")),
    _Rule("seo", 3, "S", "Keep the title between 15 and 60 characters.",
          "Titles show in full in search results.", "Low.",
          _length("title_len", TITLE_RANGE, "title")),
    _Rule("seo", 3, "S", "Keep the meta description between 50 and 160 characters.",
          "Descriptions show in full in search results.", "Low.",
          _length("description_len", DESCRIPTION_RANGE, "meta description")),
    _Rule("structure", 3, "S", "Use one <h1> per page; make the others <h2>.",
          "A clearer page outline.", "Low; styling may need adjusting.",
          _when(lambda r: _int(r, "h1") > 1, lambda r: f"{r['h1']} <h1> tags")),
    _Rule("images", 3, "S", "Set width and height on images.",
          "No layout jumps while the page loads (better Core Web Vitals).", "Low.",
          _when(lambda r: _int(r, "img_no_size") > 0,
                lambda r: f"{r['img_no_size']} of {r['images']} images lack width/height")),
    _Rule("images", 3, "M", "Serve images as WebP or AVIF.", "Smaller images, faster pages.",
          "Low; keep a JPEG fallback for old browsers.",
          _when(lambda r: _int(r, "images") >= FEW_IMAGES
                and _int(r, "img_next_gen") + _int(r, "img_optimised") == 0,
                lambda r: f"0 of {r['images']} images in a next-gen format")),
    _Rule("speed", 3, "S", "Link straight to the final URL instead of through redirects.",
          "One round trip less per visit.", "Low.",
          _when(lambda r: len(items(r, "redirects")) >= MANY_REDIRECTS,
                lambda r: f"{len(items(r, 'redirects'))} redirects")),
)  # fmt: skip


def _path(url: object) -> str:
    parts = urlsplit(str(url))
    return parts.path or "/"


def _row(rule: _Rule, hits: list[tuple[str, str]]) -> dict[str, object]:
    pages = [p for p, _ in hits]
    more = f" +{len(pages) - SHOWN} more" if len(pages) > SHOWN else ""
    shown = ", ".join(pages[:SHOWN]) + more
    evidence = "; ".join(f"{p}: {e}" for p, e in hits[:SHOWN]) if len(hits) > 1 else hits[0][1]
    return {
        "area": rule.area, "page": shown, "evidence": evidence,
        "recommendation": rule.recommendation, "benefit": rule.benefit, "risk": rule.risk,
        "effort": rule.effort, "priority": rule.priority,
    }  # fmt: skip


def _broken_row(broken: Record) -> dict[str, object]:
    sources = broken.get("linked_from")
    pages = [_path(s) for s in sources] if isinstance(sources, list) else []
    return {
        "area": "links",
        "page": ", ".join(pages[:SHOWN]) or "?",
        "evidence": f"{_path(broken['url'])} answers HTTP {broken['status']}",
        "recommendation": "Fix or remove the link, or redirect the old URL to its replacement.",
        "benefit": "No dead ends for shoppers or crawlers.",
        "risk": "Low.",
        "effort": "S",
        "priority": 1,
    }


def _site_rows(summary: Record, broken: list[Record]) -> list[dict[str, object]]:
    rows = [_broken_row(b) for b in broken[:5]]
    site = (
        ("sitemap_xml", False, 1, "seo", "no sitemap.xml found", "Publish /sitemap.xml with "
         "every product and category, and list it in robots.txt.",
         "New products get found and indexed faster.", "M"),
        ("robots_txt", False, 3, "seo", "no robots.txt (HTTP 404)", "Add a robots.txt that "
         "allows the store and names the sitemap.", "Crawlers find the sitemap.", "S"),
        ("home_organization_jsonld", False, 3, "seo", "no Organization JSON-LD on the "
         "homepage", "Add Organization JSON-LD (name, logo, social profiles).",
         "Brand details in Google's knowledge panel.", "S"),
    )  # fmt: skip
    for key, bad, priority, area, evidence, advice, benefit, effort in site:
        if summary.get(key) is bad:
            rows.append(
                {"area": area, "page": "site", "evidence": evidence, "recommendation": advice,
                 "benefit": benefit, "risk": "Low.", "effort": effort, "priority": priority}
            )  # fmt: skip
    if summary.get("pages_measured") and not summary.get("product_pages"):
        rows.append(
            {"area": "structure", "page": "/", "priority": 2, "effort": "M", "risk": "Low.",
             "evidence": f"no product page reached from the homepage within "
                         f"{summary['pages_audited']} pages",
             "recommendation": "Feature real products on the homepage (new, best-selling).",
             "benefit": "Shorter path from landing to buying."}
        )  # fmt: skip
    return rows


def findings_for(
    summary: Record, records: list[Record], broken: list[Record]
) -> list[dict[str, object]]:
    """Every finding, most urgent first."""
    rows = _site_rows(summary, broken)
    for rule in _PAGE_RULES:
        hits = [(_path(r["url"]), e) for r in records if (e := rule.applies(r))]
        if hits:
            rows.append(_row(rule, hits))
    return sorted(rows, key=lambda row: int(str(row["priority"])))

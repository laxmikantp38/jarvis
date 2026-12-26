"""One product page into a `Product`, from the tags the store already publishes.

The stores render schema.org JSON-LD (a `ProductGroup` whose variants carry the
offers) and Open Graph meta. JSON-LD wins where both exist: it carries the full
name and price, whereas `og:title` is cut short and decorated for link
previews. Open Graph fills whatever JSON-LD leaves empty.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

from aos.ports.media import Product

_PRODUCT_TYPES = frozenset({"Product", "ProductGroup"})
# Social-preview decoration the store appends to titles, e.g.
# "Anarkali Set ... · ₹ 1,925 | GHUMR" or "Shoes… | GHUMR Bazaar".
_PRICE_IN_TITLE = re.compile(r"\s*[·•|-]\s*(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?).*$")
_BRAND_SUFFIX = re.compile(r"\s*\|\s*GHUMR(?:\s+Bazaar)?\s*$", re.IGNORECASE)


def parse_product(html: str, url: str) -> Product:
    page = _PageParser()
    page.feed(html)
    page.close()
    ld = _best_ld_product(page.ld_blocks)
    meta = page.meta

    og_title, title_price = clean_title(_first(meta, "og:title") or page.title)
    title = _text(ld.get("name")) or og_title
    description = _text(ld.get("description")) or _first(meta, "og:description")
    description = description or _first(meta, "description")
    amount = _ld_price(ld) or _first(meta, "product:price:amount") or title_price
    currency = _ld_currency(ld) or _first(meta, "product:price:currency") or "INR"
    images = _unique([*_ld_images(ld.get("image")), *meta.get("og:image", [])])
    return Product(
        url=url,
        title=title,
        description=description,
        price=format_price(amount, currency),
        images=tuple(images),
        category=_text(ld.get("category")),
        category_url=category_page(page.ld_blocks, url),
    )


def clean_title(raw: str) -> tuple[str, str]:
    """Strip the price and brand decoration; return (title, price found in it)."""
    title = _BRAND_SUFFIX.sub("", raw.strip())
    price = ""
    match = _PRICE_IN_TITLE.search(title)
    if match:
        price = match.group(1).replace(",", "")
        title = title[: match.start()]
    return title.strip(), price


def format_price(amount: str, currency: str = "INR") -> str:
    """'1925.00' -> '₹1,925'. Empty in, empty out; unparseable passes through."""
    if not amount:
        return ""
    try:
        value = Decimal(amount.replace(",", ""))
    except InvalidOperation:
        return amount
    shown = f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"
    return f"₹{shown}" if currency.upper() == "INR" else f"{shown} {currency.upper()}"


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, list[str]] = {}
        self.ld_blocks: list[str] = []
        self.title = ""
        self._capture: str | None = None
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = {key: value or "" for key, value in attrs}
        if tag == "meta":
            key = found.get("property") or found.get("name") or ""
            if key and "content" in found:
                self.meta.setdefault(key.lower(), []).append(found["content"].strip())
        elif tag == "script" and found.get("type", "").lower() == "application/ld+json":
            self._start("ld")
        elif tag == "title" and not self.title:
            self._start("title")

    def handle_endtag(self, tag: str) -> None:
        if self._capture is None or tag not in {"script", "title"}:
            return
        content = "".join(self._buffer).strip()
        if self._capture == "ld":
            self.ld_blocks.append(content)
        else:
            self.title = content
        self._capture = None

    def handle_data(self, data: str) -> None:
        if self._capture is not None:
            self._buffer.append(data)

    def _start(self, what: str) -> None:
        self._capture = what
        self._buffer = []


_CATEGORY_PATHS = ("/category/", "/collection/", "/collections/")


def category_page(blocks: list[str], url: str) -> str:
    """The deepest category page in the page's breadcrumb, absolute; empty when it has none."""
    found = ""
    for block in blocks:
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for node in _walk(data):
            if "BreadcrumbList" not in _types(node):
                continue
            items = node.get("itemListElement")
            for item in items if isinstance(items, list) else []:
                link = _crumb_link(item)
                if any(part in link for part in _CATEGORY_PATHS):
                    found = urllib.parse.urljoin(url, link)
    return found


def _crumb_link(item: object) -> str:
    if not isinstance(item, dict):
        return ""
    target = item.get("item")
    if isinstance(target, dict):
        target = target.get("@id") or target.get("url")
    return target if isinstance(target, str) else ""


def _best_ld_product(blocks: list[str]) -> dict[str, object]:
    candidates: list[dict[str, object]] = []
    for block in blocks:
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue  # one malformed block should not cost the rest of the page
        candidates.extend(node for node in _walk(data) if _is_product(node))
    # A group describes the whole product; a lone variant is the fallback.
    groups = [node for node in candidates if _types(node) & {"ProductGroup"}]
    return (groups or candidates or [{}])[0]


def _walk(data: object) -> Iterator[dict[str, object]]:
    if isinstance(data, list):
        for item in data:
            yield from _walk(item)
    elif isinstance(data, dict):
        yield data
        yield from _walk(data.get("@graph", []))


def _types(node: dict[str, object]) -> set[str]:
    kind = node.get("@type")
    if isinstance(kind, str):
        return {kind}
    if isinstance(kind, list):
        return {str(item) for item in kind}
    return set()


def _is_product(node: dict[str, object]) -> bool:
    return bool(_types(node) & _PRODUCT_TYPES)


def _offers(node: dict[str, object]) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    offers = node.get("offers")
    for offer in offers if isinstance(offers, list) else [offers]:
        if isinstance(offer, dict):
            found.append(offer)
    variants = node.get("hasVariant")
    for variant in variants if isinstance(variants, list) else []:
        if isinstance(variant, dict):
            found.extend(_offers(variant))
    return found


def _ld_price(node: dict[str, object]) -> str:
    """The lowest price on offer - what a 'from ₹...' line should say."""
    prices: list[Decimal] = []
    for offer in _offers(node):
        for key in ("price", "lowPrice"):
            try:
                prices.append(Decimal(str(offer.get(key, "")).replace(",", "")))
                break
            except InvalidOperation:
                continue
    return str(min(prices)) if prices else ""


def _ld_currency(node: dict[str, object]) -> str:
    for offer in _offers(node):
        currency = offer.get("priceCurrency")
        if isinstance(currency, str) and currency:
            return currency
    return ""


def _ld_images(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return _ld_images(value.get("url") or value.get("contentUrl"))
    if isinstance(value, list):
        return [url for item in value for url in _ld_images(item)]
    return []


def _text(value: object) -> str:
    if isinstance(value, dict):
        return _text(value.get("name"))
    return value.strip() if isinstance(value, str) else ""


def _first(meta: dict[str, list[str]], key: str) -> str:
    values = meta.get(key) or [""]
    return values[0]


def _unique(urls: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for url in urls:
        if url.startswith("https://") and url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered

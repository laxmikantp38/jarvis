"""The two GHUMR storefronts as a `Catalogue`, read from their public pages.

The sitemap is the index (every product lives at `<site>/product/<slug>`) and
each product page carries its own structured data, so no store API or admin
credential is needed. Both are cached on disk: the sitemap for hours, because
new products appear daily; a product for a day, because its price and photos
rarely change and the agents ask about the same few repeatedly.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import time
import urllib.parse
from dataclasses import asdict
from pathlib import Path

from aos.adapters.web.product_page import parse_product
from aos.ports.media import Product
from aos.ports.web import Fetcher, WebError

log = logging.getLogger(__name__)

SITES = {
    "ghumr": "https://ghumr.in",
    "bazaar": "https://bazaar.ghumr.in",
}
"""Short names the agents can use instead of the full origin."""

SITEMAP_TTL_SECONDS = 6 * 3600
PRODUCT_TTL_SECONDS = 24 * 3600
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_MAX_CHILD_SITEMAPS = 20
_URL_BLOCK = re.compile(r"<url>(.*?)</url>", re.IGNORECASE | re.DOTALL)
_IMAGE_LOC = re.compile(r"<image:loc>\s*([^<\s]+)\s*</image:loc>", re.IGNORECASE)


class StoreCatalogue:
    """The `Catalogue` port for the GHUMR stores (or any site with the same shape)."""

    def __init__(self, fetcher: Fetcher, cache_dir: Path) -> None:
        self._fetcher = fetcher
        self._cache = cache_dir

    def product_urls(self, site: str) -> list[str]:
        origin = site_origin(site)
        cached = self._read(self._sitemap_file(origin), SITEMAP_TTL_SECONDS)
        if isinstance(cached, list):
            return [str(url) for url in cached]
        urls = self._crawl_sitemap(origin)
        if not urls:
            # An empty answer from a live site is suspicious; do not cache it.
            raise WebError(f"no product URLs in the sitemap of {origin}")
        self._write(self._sitemap_file(origin), urls)
        return urls

    def product_images(self, site: str) -> dict[str, str]:
        """The first picture the sitemap lists for each product page; may be empty."""
        origin = site_origin(site)
        path = self._sitemap_file(origin).with_suffix(".images.json")
        cached = self._read(path, SITEMAP_TTL_SECONDS)
        if isinstance(cached, dict):
            return {str(k): str(v) for k, v in cached.items()}
        images: dict[str, str] = {}
        for text in self._sitemap_texts(origin):
            for block in _URL_BLOCK.findall(text):
                page, picture = _LOC.search(block), _IMAGE_LOC.search(block)
                if page and picture and "/product/" in page.group(1):
                    images.setdefault(page.group(1), html.unescape(picture.group(1)))
        if images:
            self._write(path, images)
        return images

    def product(self, url: str) -> Product:
        cached = self._read(self._product_file(url), PRODUCT_TTL_SECONDS)
        if isinstance(cached, dict):
            try:
                return _product_from(cached)
            except (KeyError, TypeError):
                log.debug("discarding unreadable product cache for %s", url)
        product = parse_product(self._fetcher.text(url), url)
        if not product.title:
            raise WebError(f"{url} has no product title - not a product page?")
        self._write(self._product_file(url), asdict(product))
        return product

    def search(self, site: str, words: str, limit: int = 10) -> list[str]:
        """Product URLs whose slug matches the words, best match first.

        Slugs only - no page fetches - so it is cheap enough to run on every
        question. A slug matching more of the words ranks higher.
        """
        wanted = [word for word in re.split(r"[^a-z0-9]+", words.lower()) if word]
        if not wanted:
            return []
        scored: list[tuple[int, int, str]] = []
        for position, url in enumerate(self.product_urls(site)):
            slug = url.rstrip("/").rsplit("/", 1)[-1].lower()
            score = sum(1 for word in wanted if word in slug)
            if score:
                scored.append((-score, position, url))
        scored.sort()
        return [url for _, _, url in scored[: max(limit, 0)]]

    def _sitemap_texts(self, origin: str) -> list[str]:
        root = self._fetcher.text(f"{origin}/sitemap.xml")
        if "<sitemapindex" not in root.lower():
            return [root]
        # An index points at child sitemaps; follow them one level down.
        children = [loc for loc in _LOC.findall(root) if loc.endswith(".xml")]
        return [self._fetcher.text(child) for child in children[:_MAX_CHILD_SITEMAPS]]

    def _crawl_sitemap(self, origin: str) -> list[str]:
        locations = [loc for text in self._sitemap_texts(origin) for loc in _LOC.findall(text)]
        host = urllib.parse.urlsplit(origin).netloc
        seen: set[str] = set()
        urls: list[str] = []
        for loc in locations:
            parts = urllib.parse.urlsplit(loc)
            if parts.netloc == host and "/product/" in parts.path and loc not in seen:
                seen.add(loc)
                urls.append(loc)
        return urls

    def _sitemap_file(self, origin: str) -> Path:
        host = urllib.parse.urlsplit(origin).netloc.replace(":", "_")
        return self._cache / "sitemaps" / f"{host}.json"

    def _product_file(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        return self._cache / "products" / f"{digest}.json"

    def _read(self, path: Path, ttl: float) -> object:
        try:
            if time.time() - path.stat().st_mtime > ttl:
                return None
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _write(self, path: Path, data: object) -> None:
        # The cache is an optimisation: failing to write it must not fail the read.
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_name(path.name + ".tmp")
            partial.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            partial.replace(path)
        except OSError as failure:
            log.warning("could not write cache %s: %s", path, failure)


def site_origin(site: str) -> str:
    """'bazaar', 'ghumr.in' or 'https://ghumr.in/shop' -> 'https://...' origin."""
    name = site.strip()
    if name.lower() in SITES:
        return SITES[name.lower()]
    if "://" not in name:
        name = f"https://{name}"
    parts = urllib.parse.urlsplit(name)
    if not parts.netloc:
        raise WebError(f"not a site: {site!r}")
    return f"{parts.scheme}://{parts.netloc}"


def _product_from(data: dict[str, object]) -> Product:
    images = data.get("images") or []
    return Product(
        url=str(data["url"]),
        title=str(data["title"]),
        description=str(data.get("description", "")),
        price=str(data.get("price", "")),
        images=tuple(str(image) for image in images) if isinstance(images, list) else (),
        category=str(data.get("category", "")),
        category_url=str(data.get("category_url", "")),
    )

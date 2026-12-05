"""What one HTML page says about itself: tags, structured data, images, links.

Pure parsing, no network, so every measurement can be checked against a saved
page. Stdlib `html.parser` only: a site audit must stay light on this PC, and
a page that only makes sense after a browser runs its scripts is measured as
the server sent it - which is also what a search engine sees first.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

_NEXT_GEN = (".webp", ".avif")
# Image URLs whose format is chosen per browser by an image service.
_OPTIMISED = re.compile(r"/_next/image|[?&](?:fm|format|auto)=(?:webp|avif|format)", re.I)
_SKIPPED_SCHEMES = ("mailto:", "tel:", "javascript:", "data:", "sms:", "whatsapp:")
_RESOURCE_TAGS = frozenset({"img", "script", "iframe", "source", "video", "audio", "embed"})
_STYLE_RELS = frozenset({"stylesheet", "icon", "preload", "apple-touch-icon"})


@dataclass(frozen=True, slots=True)
class Image:
    src: str
    has_alt: bool
    has_size: bool


@dataclass(frozen=True, slots=True)
class Link:
    url: str
    in_nav: bool


@dataclass(slots=True)
class PageFacts:
    """Everything measured from one page's HTML. `None` means the tag is absent."""

    title: str | None = None
    description: str | None = None
    canonical: str | None = None
    robots: str | None = None
    viewport: str | None = None
    h1: int = 0
    open_graph: list[str] = field(default_factory=list)
    twitter: list[str] = field(default_factory=list)
    jsonld_types: list[str] = field(default_factory=list)
    jsonld_invalid: int = 0
    hreflang: list[str] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)
    next_gen_sources: int = 0
    links: list[Link] = field(default_factory=list)
    blocking_scripts: int = 0
    insecure_resources: list[str] = field(default_factory=list)

    def next_gen_images(self) -> int:
        return self.next_gen_sources + sum(
            1 for i in self.images if urlsplit(i.src).path.lower().endswith(_NEXT_GEN)
        )

    def optimised_images(self) -> int:
        """Images served through a service that picks WebP/AVIF per browser."""
        return sum(1 for i in self.images if _OPTIMISED.search(i.src))


def parse_page(html: str, base_url: str) -> PageFacts:
    parser = _PageParser(base_url)
    parser.feed(html)
    parser.close()
    return parser.facts


def same_site(host: str, other: str) -> bool:
    """One site: the same host, give or take a leading www. Subdomains are other sites."""
    return _bare(host) == _bare(other)


def _bare(host: str) -> str:
    host = host.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


class _PageParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.facts = PageFacts()
        self._base = base_url
        self._secure = urlsplit(base_url).scheme == "https"
        self._in_head = True
        self._in_title = False
        self._title: list[str] = []
        self._nav_depth = 0
        self._jsonld: list[str] | None = None
        self._handlers: dict[str, Callable[[dict[str, str]], None]] = {
            "meta": self._meta,
            "link": self._link,
            "a": self._anchor,
            "img": self._image,
            "script": self._script,
        }

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = {k.lower(): (v or "") for k, v in attrs}
        if tag == "body":
            self._in_head = False
        elif tag == "title" and self._in_head and self.facts.title is None:
            self._in_title = True
        elif tag in {"nav", "header"}:
            self._nav_depth += 1
        elif tag == "h1":
            self.facts.h1 += 1
        elif tag == "source" and found.get("type", "").lower() in {"image/webp", "image/avif"}:
            self.facts.next_gen_sources += 1
        elif handler := self._handlers.get(tag):
            handler(found)
        if tag in _RESOURCE_TAGS:
            self._insecure(found.get("src", ""))

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self._in_head = False
        elif tag == "title" and self._in_title:
            self._in_title = False
            self.facts.title = re.sub(r"\s+", " ", "".join(self._title)).strip()
        elif tag in {"nav", "header"}:
            self._nav_depth = max(self._nav_depth - 1, 0)
        elif tag == "script" and self._jsonld is not None:
            self._read_jsonld("".join(self._jsonld))
            self._jsonld = None

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title.append(data)
        elif self._jsonld is not None:
            self._jsonld.append(data)

    def _meta(self, found: dict[str, str]) -> None:
        name = (found.get("name") or found.get("property") or "").lower().strip()
        content = found.get("content", "").strip()
        if name == "description" and self.facts.description is None:
            self.facts.description = content
        elif name == "robots" and self.facts.robots is None:
            self.facts.robots = content.lower()
        elif name == "viewport" and self.facts.viewport is None:
            self.facts.viewport = content
        elif name.startswith("og:") and name not in self.facts.open_graph:
            self.facts.open_graph.append(name)
        elif name.startswith("twitter:") and name not in self.facts.twitter:
            self.facts.twitter.append(name)

    def _link(self, found: dict[str, str]) -> None:
        rels = set(found.get("rel", "").lower().split())
        href = found.get("href", "").strip()
        if "canonical" in rels and self.facts.canonical is None:
            self.facts.canonical = urljoin(self._base, href) if href else ""
        if "alternate" in rels and found.get("hreflang"):
            self.facts.hreflang.append(found["hreflang"])
        if rels & _STYLE_RELS:
            self._insecure(href)

    def _anchor(self, found: dict[str, str]) -> None:
        href = found.get("href", "").strip()
        if not href or href.startswith("#") or href.lower().startswith(_SKIPPED_SCHEMES):
            return
        url = urljoin(self._base, href).split("#")[0]
        if urlsplit(url).scheme in {"http", "https"}:
            self.facts.links.append(Link(url, self._nav_depth > 0))

    def _image(self, found: dict[str, str]) -> None:
        src = found.get("src") or found.get("data-src") or ""
        if not src and (srcset := found.get("srcset", "").strip()):
            src = srcset.split(",")[0].strip().split(" ")[0]
        if src.startswith("data:"):
            return
        self.facts.images.append(
            Image(
                src=urljoin(self._base, src) if src else "",
                has_alt="alt" in found,
                has_size=bool(found.get("width") and found.get("height")),
            )
        )

    def _script(self, found: dict[str, str]) -> None:
        kind = found.get("type", "").lower()
        if kind == "application/ld+json":
            self._jsonld = []
        elif (
            self._in_head
            and found.get("src")
            and "async" not in found
            and "defer" not in found
            and kind != "module"
        ):
            self.facts.blocking_scripts += 1

    def _insecure(self, src: str) -> None:
        if self._secure and src.strip().lower().startswith("http://"):
            self.facts.insecure_resources.append(src.strip())

    def _read_jsonld(self, text: str) -> None:
        try:
            data = json.loads(text)
        except ValueError:
            self.facts.jsonld_invalid += 1
            return
        for kind in _types_in(data):
            if kind not in self.facts.jsonld_types:
                self.facts.jsonld_types.append(kind)


def _types_in(data: object) -> list[str]:
    """Every @type in a JSON-LD block, nested ones (offers, @graph) included."""
    found: list[str] = []
    if isinstance(data, list):
        for item in data:
            found.extend(_types_in(item))
    elif isinstance(data, dict):
        kind = data.get("@type")
        if isinstance(kind, str):
            found.append(kind)
        elif isinstance(kind, list):
            found.extend(str(k) for k in kind)
        for value in data.values():
            if isinstance(value, (dict, list)):
                found.extend(_types_in(value))
    return found

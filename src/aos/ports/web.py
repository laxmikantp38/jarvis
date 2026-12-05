"""Reading the public web: one fetcher, and a store catalogue on top of it."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from aos.ports.media import Product


class WebError(RuntimeError):
    """The fetch failed. Never confused with an empty page."""


class Fetcher(Protocol):
    def text(self, url: str) -> str: ...

    def download(self, url: str, out: Path) -> Path: ...


class Catalogue(Protocol):
    """A store's products, read from its own public pages."""

    def product_urls(self, site: str) -> list[str]:
        """Every /product/ URL in the site's sitemap."""
        ...

    def product(self, url: str) -> Product: ...


class AuditFailed(RuntimeError):
    """A site audit could not run (homepage unreachable, robots.txt forbids it...)."""


class SiteAuditor(Protocol):
    def audit(self, url: str, pages: int) -> dict[str, object]:
        """Crawl politely from `url` and measure up to `pages` pages.

        Returns {"summary": {...}, "pages": [...], "findings": [...], ...}. Raises
        AuditFailed when the homepage itself could not be measured.
        """
        ...


class AuditStore(Protocol):
    """Saved audits, one JSON file each, kept per workspace."""

    def save(self, workspace: str, audit: dict[str, object]) -> Path: ...

    def latest(self, workspace: str, count: int) -> list[tuple[Path, dict[str, object]]]:
        """Up to `count` audits of `workspace`, newest first."""
        ...

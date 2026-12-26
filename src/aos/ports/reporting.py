"""Read-only Google reporting (GA4, Search Console, Merchant Center): a port, so fixtures can stand in.

Reads only. The error classes are kept apart so the report can say exactly what
is wrong (no key, key refused, rate limit, Google down) and none of their messages holds a
credential.
"""

from __future__ import annotations

from typing import Any, Protocol


class ReportingError(RuntimeError):
    """Google reporting could not answer. The message never contains the credential."""


class NotConnected(ReportingError):
    """No service-account key or no property / site is set up here: a clean 'not connected'."""


class Refused(ReportingError):
    """Google refused the key or its access (401, 403): wrong key, API off, or no Viewer role."""


class RateLimited(ReportingError):
    """Google is rate limiting this project (429)."""


class ServerError(ReportingError):
    """Google answered 5xx."""


class Unavailable(ReportingError):
    """Unreachable, slow, a bad request (400/404) or an answer that was not JSON."""


GA4_REPORTS = ("ga4_channels", "ga4_landing", "ga4_events")
SEARCH_REPORTS = ("gsc_queries", "gsc_pages")
MERCHANT_READS = ("merchant_account", "merchant_products")
"""Merchant API GETs: the account itself, and one page of its products."""
MERCHANT_QUERIES = ("merchant_perf_top", "merchant_perf_total")
"""Merchant reports.search queries (a POST that only reads): per-product and total performance."""


class GoogleReporting(Protocol):
    def ga4(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        """GA4 `properties.runReport` for report `name`; the raw JSON reply."""
        ...

    def search(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        """Search Console `searchAnalytics.query` for report `name`; the raw JSON reply."""
        ...

    def merchant(self, name: str, params: dict[str, str]) -> dict[str, Any]:
        """A Merchant API GET for `name` (`pageSize` / `pageToken` only); the raw JSON reply."""
        ...

    def merchant_query(self, name: str, query: str, page_size: int) -> dict[str, Any]:
        """Merchant `reports.search` for `name`: a read-only query; the raw JSON reply."""
        ...

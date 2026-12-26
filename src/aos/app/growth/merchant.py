"""Read Google Merchant Center (the product feed behind Google Shopping) into a `Merchant`.

Reads only. The products are paged with a hard cap on pages and on page size; if the cap is hit the
result says it is not complete instead of presenting a partial count as the whole. The 28-day
performance report is a separate, optional read: if Google refuses it or has no data, the report
says "not available" and shows no number. A part that cannot be read stays empty and a gap says why.
"""

from __future__ import annotations

import urllib.parse
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from aos.domain.growth.merchant import (
    DESTINATIONS,
    EXAMPLES,
    TOP_ISSUES,
    DestinationCounts,
    IssueGroup,
    Merchant,
    Performance,
    PerfRow,
)
from aos.ports.reporting import GoogleReporting, NotConnected, ReportingError

PAGE_SIZE = 250
MAX_PAGES = 20
"""At most 5,000 products per run; more than that is reported as 'not complete', not read."""
DAYS = 28
LAG_DAYS = 2
"""Merchant reports lag, so the performance window ends two days back."""
TOP_ROWS = 10
NOT_CONNECTED = (
    "Google Merchant Center is not connected, so there is no Google Shopping feed or performance "
    "data. Nothing is estimated."
)


def _window(end: date) -> tuple[date, date]:
    stop = end - timedelta(days=LAG_DAYS)
    return stop - timedelta(days=DAYS - 1), stop


def _perf_query(end: date, fields: str, tail: str = "") -> str:
    first, last = _window(end)
    return (
        f"SELECT {fields} FROM product_performance_view "  # noqa: S608 - a fixed text, not user input
        f"WHERE date BETWEEN '{first.isoformat()}' AND '{last.isoformat()}'{tail}"
    )


def collect_merchant(
    reporting: GoogleReporting, shop_published: int | None, end: date, shop_host: str = ""
) -> Merchant:
    """`end` is the last India calendar day to include; `shop_host` keeps other sites' products out."""
    gaps: list[str] = []
    try:
        account = reporting.merchant("merchant_account", {})
    except NotConnected as failure:
        return Merchant(gaps=[f"Merchant Center: not connected ({failure})"])
    except ReportingError as failure:
        return Merchant(gaps=[f"Merchant Center: {failure}"])
    products, complete, other = _read_products(reporting, shop_host, gaps)
    if products is None:
        return Merchant(gaps=gaps)
    performance, note = _performance(reporting, end)
    return Merchant(
        ok=True,
        account=str(account.get("accountName") or account.get("name") or ""),
        products=len(products),
        other_feeds=other,
        read=len(products) + other,
        complete=complete,
        shop_published=shop_published,
        destinations=_destinations(products),
        issues=_issues(products),
        performance=performance,
        performance_note=note,
        gaps=gaps,
    )


def _host(product: dict[str, Any]) -> str:
    link = (product.get("productAttributes") or {}).get("link")
    return (urllib.parse.urlsplit(str(link or "")).hostname or "").lower()


def _read_products(
    reporting: GoogleReporting, shop_host: str, gaps: list[str]
) -> tuple[list[dict[str, Any]] | None, bool, int]:
    """(the shop's products, whether the read reached the end, products of other sites)."""
    kept: list[dict[str, Any]] = []
    other = 0
    token = ""
    for page in range(MAX_PAGES):
        try:
            reply = reporting.merchant(
                "merchant_products", {"pageSize": str(PAGE_SIZE), "pageToken": token}
            )
        except ReportingError as failure:
            gaps.append(f"Merchant Center products: {failure}")
            if page == 0:
                return None, False, 0
            gaps.append(f"only {len(kept) + other} products were read before that failure")
            return kept, False, other
        for item in reply.get("products") or []:
            if not isinstance(item, dict):
                continue
            if shop_host and _host(item) != shop_host:
                other += 1
            else:
                kept.append(item)
        token = str(reply.get("nextPageToken") or "")
        if not token:
            return kept, True, other
    gaps.append(
        f"only the first {MAX_PAGES * PAGE_SIZE:,} products were read (the page cap), so the "
        "Merchant counts are partial"
    )
    return kept, False, other


def _destinations(products: list[dict[str, Any]]) -> dict[str, DestinationCounts]:
    out: dict[str, DestinationCounts] = {}
    for key, _label in DESTINATIONS:
        seen: Counter[str] = Counter()
        for item in products:
            status = _status_in(item, key)
            if status:
                seen[status] += 1
        listed = sum(seen.values())
        out[key] = DestinationCounts(
            approved=seen["approved"],
            pending=seen["pending"],
            disapproved=seen["disapproved"],
            not_listed=len(products) - listed,
        )
    return out


def _status_in(item: dict[str, Any], context: str) -> str:
    """approved, pending, disapproved, or '' when the destination does not list the product."""
    for found in (item.get("productStatus") or {}).get("destinationStatuses") or []:
        if not isinstance(found, dict) or found.get("reportingContext") != context:
            continue
        for word in ("approved", "pending", "disapproved"):
            if found.get(f"{word}Countries"):
                return word
    return ""


def _issues(products: list[dict[str, Any]]) -> tuple[IssueGroup, ...]:
    """Item-level issues grouped by code and severity, each counted once per product."""
    counts: Counter[tuple[str, str, str]] = Counter()
    examples: dict[tuple[str, str, str], list[str]] = {}
    for item in products:
        offer = str(item.get("offerId") or "")
        keys = {
            (str(i.get("code", "")), str(i.get("severity", "")), str(i.get("description", "")))
            for i in (item.get("productStatus") or {}).get("itemLevelIssues") or []
            if isinstance(i, dict)
        }
        for key in keys:
            counts[key] += 1
            found = examples.setdefault(key, [])
            if offer and len(found) < EXAMPLES:
                found.append(offer)
    ranked = sorted(counts.items(), key=lambda kv: (_severity_rank(kv[0][1]), -kv[1], kv[0][0]))
    return tuple(
        IssueGroup(code, description, severity, count, tuple(examples[(code, severity, description)]))
        for (code, severity, description), count in ranked[:TOP_ISSUES]
    )


def _severity_rank(severity: str) -> int:
    return {"DISAPPROVED": 0, "DEMOTED": 1}.get(severity, 2)


# --- performance ------------------------------------------------------------------------------


def _performance(reporting: GoogleReporting, end: date) -> tuple[Performance | None, str]:
    first, last = _window(end)
    period = f"{first} to {last}"
    totals_query = _perf_query(end, "impressions, clicks")
    top_query = _perf_query(
        end,
        "offer_id, title, impressions, clicks, click_through_rate",
        " ORDER BY impressions DESC LIMIT " + str(TOP_ROWS),
    )
    try:
        total = _first_view(reporting.merchant_query("merchant_perf_total", totals_query, 1))
        top = reporting.merchant_query("merchant_perf_top", top_query, TOP_ROWS)
    except NotConnected:
        return None, "not available (Merchant Center is not connected)"
    except ReportingError as failure:
        return None, f"not available (Google did not give it: {failure})"
    if total is None or _int(total.get("impressions")) <= 0:
        return None, "not available (Google has no performance data for the period)"
    rows = tuple(
        row
        for row in (_perf_row(r) for r in top.get("results") or [] if isinstance(r, dict))
        if row is not None
    )
    return (
        Performance(period, _int(total.get("impressions")), _int(total.get("clicks")), rows),
        "",
    )


def _first_view(reply: dict[str, Any]) -> dict[str, Any] | None:
    for result in reply.get("results") or []:
        view = result.get("productPerformanceView") if isinstance(result, dict) else None
        if isinstance(view, dict):
            return view
    return None


def _perf_row(result: dict[str, Any]) -> PerfRow | None:
    view = result.get("productPerformanceView")
    if not isinstance(view, dict) or not view.get("offerId"):
        return None
    try:
        ctr = (Decimal(str(view.get("clickThroughRate", 0))) * 100).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return PerfRow(
        str(view["offerId"]),
        str(view.get("title", "")),
        _int(view.get("impressions")),
        _int(view.get("clicks")),
        ctr,
    )


def _int(value: Any) -> int:
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return 0


def check_merchant(reporting: GoogleReporting) -> list[str]:
    """`growth-report --check-google`: OK or failed, and a product count only. Reads, never writes."""
    label = "Merchant Center"
    try:
        reporting.merchant("merchant_account", {})
        gaps: list[str] = []
        products, complete, other = _read_products(reporting, "", gaps)
    except NotConnected as failure:
        return [f"{label}: failed - not connected ({failure})"]
    except ReportingError as failure:
        return [f"{label}: failed - {failure}"]
    if products is None:
        return [f"{label}: failed - {gaps[0] if gaps else 'products could not be read'}"]
    count = len(products) + other
    return [f"{label}: OK ({count:,} products{'' if complete else ', partial'})"]

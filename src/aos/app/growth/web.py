"""Read GA4 and Search Console for the last 28 days and turn the replies into a `Web`.

Reads only: three GA4 reports and two Search Console reports, five calls in all, once per growth
report run (no worker). A part that cannot be read stays empty and a gap says why; if neither
source is connected the result is a clean "not connected". The Business API gives the order count
for the same 28 days (test orders already left out) so a visit-to-order rate can be estimated.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from aos.domain.growth.web import FUNNEL, Channel, LandingPage, SearchRow, Web
from aos.ports.business import BusinessApi, BusinessApiError
from aos.ports.reporting import GoogleReporting, NotConnected, ReportingError

DAYS = 28
SEARCH_LAG_DAYS = 2
"""Search Console data lags by about two days, so its window ends two days back."""
GA4_ROWS = 100
SEARCH_ROWS = 250
COUNTRY = "ind"
"""Search Console's three-letter code for India."""


def ga4_bodies(end: date) -> dict[str, dict[str, Any]]:
    window = [
        {"startDate": (end - timedelta(days=DAYS - 1)).isoformat(), "endDate": end.isoformat()}
    ]
    return {
        "ga4_channels": {
            "dateRanges": window,
            "dimensions": [{"name": "sessionSourceMedium"}],
            "metrics": [{"name": "sessions"}, {"name": "totalUsers"}],
            "metricAggregations": ["TOTAL"],
            "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
            "limit": GA4_ROWS,
        },
        "ga4_landing": {
            "dateRanges": window,
            "dimensions": [{"name": "landingPage"}],
            "metrics": [{"name": "sessions"}],
            "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
            "limit": 10,
        },
        "ga4_events": {
            "dateRanges": window,
            "dimensions": [{"name": "date"}, {"name": "eventName"}],
            "metrics": [{"name": "eventCount"}],
            "dimensionFilter": {
                "filter": {
                    "fieldName": "eventName",
                    "inListFilter": {"values": list(FUNNEL)},
                }
            },
            "limit": 1000,
        },
    }


def search_bodies(end: date, dimension: str) -> dict[str, Any]:
    stop = end - timedelta(days=SEARCH_LAG_DAYS)
    return {
        "startDate": (stop - timedelta(days=DAYS - 1)).isoformat(),
        "endDate": stop.isoformat(),
        "dimensions": [dimension],
        "dimensionFilterGroups": [
            {"filters": [{"dimension": "country", "operator": "equals", "expression": COUNTRY}]}
        ],
        "rowLimit": SEARCH_ROWS,
        "dataState": "final",
    }


def collect_web(reporting: GoogleReporting, api: BusinessApi, end: date) -> Web:
    """`end` is the last India calendar day to include (yesterday for a report run today)."""
    gaps: list[str] = []
    ga4 = _read_ga4(reporting, end, gaps)
    search = _read_search(reporting, end, gaps)
    orders = _orders(api, end, gaps) if ga4 is not None else None
    stop = end - timedelta(days=SEARCH_LAG_DAYS)
    return Web(
        ga4_ok=ga4 is not None,
        search_ok=search is not None,
        ga4_period=f"{end - timedelta(days=DAYS - 1)} to {end}" if ga4 is not None else "",
        search_period=(
            f"{stop - timedelta(days=DAYS - 1)} to {stop}" if search is not None else ""
        ),
        **(ga4 or {}),
        **(search or {}),
        orders_same_period=orders,
        gaps=gaps,
    )


def _guard(name: str, gaps: list[str], call: Any) -> dict[str, Any] | None:
    try:
        return dict(call())
    except NotConnected as failure:
        gaps.append(f"{name}: not connected ({failure})")
    except ReportingError as failure:
        gaps.append(f"{name}: {failure}")
    return None


def _read_ga4(reporting: GoogleReporting, end: date, gaps: list[str]) -> dict[str, Any] | None:
    bodies = ga4_bodies(end)
    channels = _guard(
        "Google Analytics", gaps, lambda: reporting.ga4("ga4_channels", bodies["ga4_channels"])
    )
    if channels is None:
        return None  # not connected or refused: the other reports would fail the same way
    out: dict[str, Any] = {}
    rows = _rows(channels)
    out["channels"] = tuple(
        Channel(d[0], _int(m[0]), _int(m[1])) for d, m in rows if d and len(m) > 1
    )
    total = _total(channels)
    out["sessions"] = _int(total[0]) if total else sum(c.sessions for c in out["channels"])
    out["users"] = _int(total[1]) if total and len(total) > 1 else None
    landing = _guard(
        "GA4 landing pages", gaps, lambda: reporting.ga4("ga4_landing", bodies["ga4_landing"])
    )
    out["landing"] = tuple(
        LandingPage(d[0], _int(m[0])) for d, m in _rows(landing or {}) if d and m
    )
    events = _guard("GA4 events", gaps, lambda: reporting.ga4("ga4_events", bodies["ga4_events"]))
    if events is not None:
        counts: dict[str, int] = dict.fromkeys(FUNNEL, 0)
        for d, m in _rows(events):
            if len(d) > 1 and d[1] in counts and m:
                counts[d[1]] += _int(m[0])
        out["events"] = counts
    if len(out["channels"]) >= GA4_ROWS:
        gaps.append(f"only the top {GA4_ROWS} source/medium rows were read")
    return out


def _read_search(reporting: GoogleReporting, end: date, gaps: list[str]) -> dict[str, Any] | None:
    queries = _guard(
        "Search Console", gaps, lambda: reporting.search("gsc_queries", search_bodies(end, "query"))
    )
    if queries is None:
        return None
    pages = _guard(
        "Search Console pages",
        gaps,
        lambda: reporting.search("gsc_pages", search_bodies(end, "page")),
    )
    out: dict[str, Any] = {"queries": _search_rows(queries), "pages": _search_rows(pages or {})}
    if len(out["queries"]) >= SEARCH_ROWS:
        gaps.append(f"only the top {SEARCH_ROWS} queries were read")
    return out


def _orders(api: BusinessApi, end: date, gaps: list[str]) -> int | None:
    span = {"from": (end - timedelta(days=DAYS - 1)).isoformat(), "to": end.isoformat()}
    try:
        data = api.get("summary", span).get("data") or {}
        counted = (data.get("orders") or {}).get("counted")
        return int(counted) if counted is not None else None
    except (BusinessApiError, ValueError, TypeError, AttributeError):
        gaps.append("orders for the 28 days could not be read, so no visit-to-order rate is shown")
        return None


# --- reading Google's shapes ------------------------------------------------------------------


def _rows(reply: dict[str, Any]) -> list[tuple[list[str], list[str]]]:
    out: list[tuple[list[str], list[str]]] = []
    for row in reply.get("rows") or []:
        if not isinstance(row, dict):
            continue
        dims = [
            str(v.get("value", "")) for v in row.get("dimensionValues") or [] if isinstance(v, dict)
        ]
        mets = [
            str(v.get("value", "0")) for v in row.get("metricValues") or [] if isinstance(v, dict)
        ]
        out.append((dims, mets))
    return out


def _total(reply: dict[str, Any]) -> list[str] | None:
    totals = reply.get("totals") or []
    if totals and isinstance(totals[0], dict):
        return [str(v.get("value", "0")) for v in totals[0].get("metricValues") or []]
    return None


def _int(value: str) -> int:
    try:
        return int(Decimal(value))
    except (InvalidOperation, ValueError):
        return 0


def _search_rows(reply: dict[str, Any]) -> tuple[SearchRow, ...]:
    out: list[SearchRow] = []
    for row in reply.get("rows") or []:
        try:
            out.append(
                SearchRow(
                    key=str(row["keys"][0]),
                    clicks=int(row.get("clicks", 0)),
                    impressions=int(row.get("impressions", 0)),
                    ctr_pct=(Decimal(str(row.get("ctr", 0))) * 100).quantize(Decimal("0.01")),
                    position=Decimal(str(row.get("position", 0))).quantize(Decimal("0.1")),
                )
            )
        except (KeyError, IndexError, TypeError, ValueError, InvalidOperation):
            continue
    return tuple(out)


def check_google(reporting: GoogleReporting, end: date) -> list[str]:
    """One tiny read from each source for `growth-report --check-google`: OK/failed and counts only."""
    out: list[str] = []
    ga_body = {
        "dateRanges": [{"startDate": end.isoformat(), "endDate": end.isoformat()}],
        "metrics": [{"name": "sessions"}],
        "limit": 1,
    }
    sc_body = {
        "startDate": (end - timedelta(days=7)).isoformat(),
        "endDate": (end - timedelta(days=SEARCH_LAG_DAYS)).isoformat(),
        "dimensions": ["query"],
        "rowLimit": 1,
    }
    for label, call, unit in (
        ("Google Analytics 4", lambda: reporting.ga4("ga4_channels", ga_body), "rows"),
        ("Search Console", lambda: reporting.search("gsc_queries", sc_body), "rows"),
    ):
        try:
            reply = call()
            out.append(f"{label}: OK ({len(reply.get('rows') or [])} {unit} returned)")
        except NotConnected as failure:
            out.append(f"{label}: failed - not connected ({failure})")
        except ReportingError as failure:
            out.append(f"{label}: failed - {failure}")
    return out

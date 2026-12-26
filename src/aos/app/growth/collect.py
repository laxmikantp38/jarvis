"""Read the Business API and turn its replies into a `Snapshot`, writing down what is missing.

Reads summary, margin, health, stock (once) and the product list (paged). A reply that cannot be read does not
stop the rest: its part of the snapshot stays unknown and a gap says why. If nothing can be read
at all the snapshot is `available = False` with the reason (no key, 503, key refused, network).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from aos.domain.growth.figures import figure, money, number
from aos.domain.growth.snapshot import Margin, ProductRow, Snapshot, StockRange
from aos.ports.business import BusinessApi, BusinessApiError, NotConfigured

PAGE = "200"
NO_TRAFFIC_GAP = (
    "visit-to-order conversion is not available: there is no site traffic or session data "
    "connected (GA4 is not wired), only the checkout funnel"
)
STOCK_GAP = (
    "the stock counts could not be read, so how many published products can really be bought "
    "(supplier freshness rule) is unknown; the in-stock figures below ignore that rule"
)
MAX_PAGES = 10
"""At most 2,000 products per run; more than that is reported as a gap, not read."""


def _dig(raw: Any, *path: str) -> Any:
    for step in path:
        if not isinstance(raw, dict):
            return None
        raw = raw.get(step)
    return raw


def collect(
    api: BusinessApi, start: date, end: date, now: datetime
) -> Snapshot:
    """`start` and `end` are India calendar days, `end` included."""
    span = {"from": start.isoformat(), "to": end.isoformat()}
    gaps: list[str] = []
    warnings: list[str] = []
    out: dict[str, Any] = {}
    reasons: list[str] = []

    def read(endpoint: str, params: dict[str, str]) -> dict[str, Any] | None:
        try:
            reply = api.get(endpoint, params)
        except NotConfigured as failure:
            reasons.append(str(failure))
            return None
        except BusinessApiError as failure:
            gaps.append(f"{endpoint}: {failure}")
            reasons.append(str(failure))
            return None
        warnings.extend(str(w) for w in reply.get("warnings", []) if w)
        return dict(reply.get("data") or {})

    summary = read("summary", span)
    if summary is not None:
        out.update(_from_summary(summary))
    margin = read("margin", span)
    if margin is not None:
        out["margin"] = _margin(margin)
    elif summary is not None:
        gaps.append("margin could not be read, so no margin is reported")
    health = read("health", {})
    if health is not None:
        out["newest_order_at"] = str(health.get("newest_order_at") or "")
        out["newest_product_sync_at"] = str(health.get("newest_product_sync_at") or "")
        if not health.get("newest_product_sync_at"):
            gaps.append("no product sync time is recorded, so stock freshness is unknown")
    stock = read("stock", {})
    if stock is not None:
        found = _stock(stock)
        if found is None:
            gaps.append("stock: the stock counts were not in the expected shape")
        else:
            out["stock"] = found
    else:
        gaps.append(STOCK_GAP)
    products, total = _products(api, span, gaps)
    if products is not None:
        out["products"], out["products_total"] = products, total

    if summary is None and margin is None and health is None and products is None:
        return Snapshot(
            period_from=span["from"],
            period_to=span["to"],
            generated_at=now.isoformat(),
            available=False,
            reason=reasons[0] if reasons else "the Business API could not be read",
            gaps=gaps,
        )
    _note_missing(out, gaps)
    return Snapshot(
        period_from=span["from"],
        period_to=span["to"],
        generated_at=now.isoformat(),
        warnings=tuple(dict.fromkeys(warnings)),
        gaps=gaps,
        **out,
    )


def _from_summary(d: dict[str, Any]) -> dict[str, Any]:
    kinds = tuple(
        (str(k.get("kind", "unknown")), number(k.get("orders")) or 0, money(k.get("revenue")))
        for k in (_dig(d, "traffic", "by_kind") or [])
        if isinstance(k, dict)
    )
    return {
        "revenue": money(_dig(d, "revenue", "completed")),
        "aov": money(_dig(d, "revenue", "aov")),
        "orders_counted": number(_dig(d, "orders", "counted")),
        "orders_completed": number(_dig(d, "orders", "completed")),
        "checkouts": number(_dig(d, "funnel", "checkout_started")),
        "payment_started": number(_dig(d, "funnel", "payment_started")),
        "placed": number(_dig(d, "funnel", "placed")),
        "payment_started_pct": money(_dig(d, "funnel", "payment_started_pct")),
        "placed_pct": money(_dig(d, "funnel", "placed_pct")),
        "cancellations": number(_dig(d, "cancellations", "orders")),
        "refunds": number(_dig(d, "refunds", "orders")),
        "failed_payment_attempts": number(_dig(d, "payment_failures", "failed_payment_attempts")),
        "orders_payment_failed": number(_dig(d, "payment_failures", "orders_payment_failed")),
        "test_orders_excluded": number(_dig(d, "test_orders", "placed")),
        "attributed_pct": money(_dig(d, "traffic", "attributed_pct")),
        "by_kind": kinds,
        "new_customers": number(_dig(d, "customers", "new")),
        "returning_customers": number(_dig(d, "customers", "returning")),
    }


def _stock(d: dict[str, Any]) -> StockRange | None:
    published = d.get("published")
    if not isinstance(published, dict):
        return None
    counts = [number(published.get(k)) for k in ("total", "on_sale", "sellable_min", "sellable_max")]
    if any(c is None for c in counts):
        return None
    total, on_sale, low, high = (int(c) for c in counts if c is not None)
    return StockRange(published=total, on_sale=on_sale, sellable_min=low, sellable_max=high)


def _margin(d: dict[str, Any]) -> Margin:
    totals = d.get("totals") or {}
    missing = tuple(
        f"{m.get('item', '?')}: {m.get('note', '')}".strip()
        for m in d.get("missing", [])
        if isinstance(m, dict)
    )
    return Margin(
        contribution=figure(totals.get("contribution_margin")),
        contribution_pct=money(totals.get("contribution_pct")),
        net_revenue=figure(totals.get("net_revenue_ex_tax")),
        product_cost=figure(totals.get("product_cost")),
        gateway_fee=figure(totals.get("gateway_fee")),
        shipping_cost=figure(totals.get("shipping_cost")),
        missing=missing,
    )


def _products(
    api: BusinessApi, span: dict[str, str], gaps: list[str]
) -> tuple[tuple[ProductRow, ...] | None, int | None]:
    rows: list[ProductRow] = []
    cursor = ""
    total: int | None = None
    for _ in range(MAX_PAGES):
        try:
            reply = api.get(
                "products", {**span, "status": "PUBLISHED", "limit": PAGE, "cursor": cursor}
            )
        except NotConfigured:
            return None, None
        except BusinessApiError as failure:
            gaps.append(f"products: {failure}")
            return (tuple(rows), total) if rows else (None, None)
        data = dict(reply.get("data") or {})
        total = number(data.get("total"))
        rows.extend(_product(p) for p in data.get("products", []) if isinstance(p, dict))
        cursor = str(data.get("next_cursor") or "")
        if not cursor:
            break
    if total is not None and len(rows) < total:
        gaps.append(f"only {len(rows)} of {total} published products were read")
    return tuple(rows), total


def _product(p: dict[str, Any]) -> ProductRow:
    availability = p.get("availability") or {}
    margin = p.get("margin_ex_tax") or {}
    period = p.get("period") or {}
    return ProductRow(
        slug=str(p.get("slug", "")),
        title=str(p.get("title", "")),
        status=str(p.get("status", "")),
        in_stock_variants=number(availability.get("in_stock_variants")) or 0,
        total_variants=number(availability.get("total_variants")) or 0,
        units_sold=number(period.get("units_sold")) or 0,
        sales_ex_tax=money(period.get("sales_ex_tax")),
        margin_min=money(margin.get("min")),
        margin_max=money(margin.get("max")),
        image_count=number(p.get("image_count")) or 0,
        category=str(p.get("category") or ""),
        sellable_min=number(availability.get("sellable_variants_min")),
        sellable_max=number(availability.get("sellable_variants_max")),
        oldest_sync=str(availability.get("oldest_mapping_synced_at") or ""),
    )


def _note_missing(out: dict[str, Any], gaps: list[str]) -> None:
    """Things the API does not send at all, said once so a report never implies them."""
    gaps.append(NO_TRAFFIC_GAP)
    if out.get("attributed_pct") is not None and out["attributed_pct"] < Decimal(80):
        gaps.append(f"only {out['attributed_pct']}% of orders have a known traffic source")

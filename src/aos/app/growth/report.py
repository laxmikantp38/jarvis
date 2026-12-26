"""The daily and weekly growth report: structure for the Growth tab, text for Telegram.

Every figure comes from the snapshot; a figure that is unknown reads "not available", never 0.
Money from the margin endpoint keeps its basis tag (actual, estimated, missing). Revenue is the
store's own completed-revenue figure with owner and staff test orders already left out.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from aos.app.growth.advisor import Assessment
from aos.app.growth.merchant_report import merchant_block, merchant_lines
from aos.app.growth.web_report import web_block, web_lines
from aos.domain.growth.figures import rupees
from aos.domain.growth.snapshot import ProductRow, Snapshot

TOP = 5
TELEGRAM_LIMIT = 4000
KINDS = ("daily", "weekly")


def _n(value: int | None) -> str:
    return "not available" if value is None else f"{value:,}"


def _pct(value: Decimal | None) -> str:
    return "not available" if value is None else f"{value:.1f}%"


def _sold(products: tuple[ProductRow, ...]) -> list[ProductRow]:
    return sorted(
        (p for p in products if p.units_sold > 0),
        key=lambda p: (p.sales_ex_tax or Decimal(0), p.units_sold),
        reverse=True,
    )


def _row(p: ProductRow) -> dict[str, Any]:
    return {
        "slug": p.slug,
        "title": p.title,
        "units": p.units_sold,
        "sales_ex_tax": rupees(p.sales_ex_tax),
        "in_stock_variants": p.in_stock_variants,
        "total_variants": p.total_variants,
    }


def products_block(s: Snapshot) -> dict[str, Any]:
    sold = _sold(s.published())
    top = sold[:TOP]
    bottom = [p for p in reversed(sold[TOP:])][:TOP]
    unsold = [p for p in s.published() if p.units_sold == 0 and p.in_stock_variants > 0]
    share = s.unavailable_share()
    return {
        "top": [_row(p) for p in top],
        "bottom": [_row(p) for p in bottom],
        "sold_count": len(sold),
        "in_stock_without_sales": len(unsold) if s.products_complete else None,
        "unavailable_pct": None if share is None else str(share),
        "stock": _stock_block(s),
        "complete": s.products_complete,
    }


def _stock_block(s: Snapshot) -> dict[str, Any] | None:
    if s.stock is None:
        return None
    span = s.stock.unavailable_range()
    return {
        "published": s.stock.published,
        "sellable_min": s.stock.sellable_min,
        "sellable_max": s.stock.sellable_max,
        "unbuyable_pct_min": None if span is None else str(span[0]),
        "unbuyable_pct_max": None if span is None else str(span[1]),
    }


def margin_block(s: Snapshot) -> dict[str, Any] | None:
    m = s.margin
    if m is None:
        return None
    return {
        "contribution": m.contribution.text(),
        "contribution_basis": m.contribution.basis.value,
        "contribution_pct": _pct(m.contribution_pct),
        "net_revenue": m.net_revenue.text(),
        "product_cost": m.product_cost.text(),
        "gateway_fee": m.gateway_fee.text(),
        "shipping_cost": m.shipping_cost.text(),
        "not_stored": list(m.missing),
    }


def build(
    kind: str,
    s: Snapshot,
    assessment: Assessment,
    budget: dict[str, str],
    now: datetime,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "kind": kind,
        "generated_at": now.isoformat(),
        "period": {"from": s.period_from, "to": s.period_to},
        "available": s.available,
        "reason": s.reason,
        "metrics": s.metrics(),
        "products": products_block(s) if s.available else None,
        "margin": margin_block(s) if s.available else None,
        "web": web_block(s.web) if s.available and s.web is not None else None,
        "merchant": merchant_block(s.merchant) if s.available and s.merchant is not None else None,
        "cautions": list(assessment.cautions),
        "gaps": list(dict.fromkeys(s.gaps)),
        "recommendations": [r.to_dict() for r in assessment.recommendations],
        "budget": budget,
        "newest_order_at": s.newest_order_at,
        "newest_product_sync_at": s.newest_product_sync_at,
    }
    report["text"] = text_of(report, s)
    return report


def text_of(report: dict[str, Any], s: Snapshot) -> str:
    kind = str(report["kind"]).capitalize()
    period = report["period"]
    span = period["from"] if period["from"] == period["to"] else f"{period['from']} to {period['to']}"
    lines = [f"{kind} growth report - ghumr.in", f"Period: {span} (India time)"]
    if not s.available:
        lines += [
            "",
            f"Data unavailable: {s.reason}.",
            "No number is reported because none could be read. Nothing is estimated.",
        ]
        lines += _recommendations(report) + _budget(report)
        return _fit("\n".join(lines))
    lines += ["", *_numbers(s)]
    lines += _products(report, s)
    lines += _margin(report)
    if s.web is not None:
        lines += web_lines(report["web"])
    lines += merchant_lines(report["merchant"])
    if report["cautions"]:
        lines += ["", "What the data cannot say:", *[f"- {c}" for c in report["cautions"]]]
    if report["gaps"]:
        lines += ["", "Missing or not stored:", *[f"- {g}" for g in report["gaps"][:6]]]
    lines += _recommendations(report) + _budget(report)
    return _fit("\n".join(lines))


def _numbers(s: Snapshot) -> list[str]:
    funnel = (
        f"{_n(s.checkouts)} started, {_n(s.placed)} paid ({_pct(s.placed_pct)})"
        if s.checkouts is not None
        else "not available"
    )
    out = [
        f"Revenue (test orders excluded): {rupees(s.revenue)}",
        f"Orders counted: {_n(s.orders_counted)} (completed {_n(s.orders_completed)}); "
        f"average order {rupees(s.aov)}",
        f"Test orders left out: {_n(s.test_orders_excluded)}",
        f"Checkout conversion: {funnel}",
        "Visit-to-order conversion: "
        + (
            "see Traffic below (estimated)"
            if s.web is not None and s.web.ga4_ok
            else "not available (no site traffic data connected)"
        ),
        f"Cancelled {_n(s.cancellations)}, refunded {_n(s.refunds)}, "
        f"failed payment attempts {_n(s.failed_payment_attempts)}",
        f"Orders with a known traffic source: {_pct(s.attributed_pct)}",
    ]
    if s.new_customers is not None:
        out.append(f"Customers: {_n(s.new_customers)} new, {_n(s.returning_customers)} returning")
    return out


def _products(report: dict[str, Any], s: Snapshot) -> list[str]:
    block = report["products"]
    if block is None:
        return ["", "Products: not available (the product list could not be read)."]
    out = ["", "Top products by sales (ex tax):"]
    out += [f"- {p['title'][:50]}: {p['units']} sold, {p['sales_ex_tax']}" for p in block["top"]]
    if not block["top"]:
        out.append("- none sold in the period")
    if block["bottom"]:
        out.append("Lowest sellers that did sell:")
        out += [f"- {p['title'][:50]}: {p['units']} sold, {p['sales_ex_tax']}" for p in block["bottom"]]
    if block["in_stock_without_sales"] is not None:
        out.append(
            f"In stock (by supplier count, before the freshness rule) with no sale in the period: "
            f"{block['in_stock_without_sales']:,}"
        )
    stock = s.metrics().get("products.unbuyable_range")
    if stock is None:
        out.append(
            "Published products that cannot be bought right now: not available "
            "(the stock counts could not be read)"
        )
    else:
        out.append(
            f"Cannot be bought right now: {stock} of published products "
            "because supplier data is stale"
        )
    share = block["unavailable_pct"]
    out.append(
        "By supplier stock count, before the freshness rule: "
        + ("not available" if share is None else f"{share}% have nothing in stock")
    )
    out.append(
        "Note: the shop stops selling a product whose supplier was not verified in time "
        "(48 hours for API suppliers, 7 days for CSV or feed suppliers), so the stock-count "
        "figure understates what shoppers cannot buy; the range is the better one."
    )
    return out


def _margin(report: dict[str, Any]) -> list[str]:
    m = report["margin"]
    if m is None:
        return ["", "Margin: not available (the margin report could not be read)."]
    return [
        "",
        f"Contribution margin: {m['contribution']} = {m['contribution_pct']} of net revenue "
        f"[{m['contribution_basis']}]",
        f"  net revenue {m['net_revenue']}; product cost {m['product_cost']}; "
        f"gateway fee {m['gateway_fee']}; our shipping {m['shipping_cost']}",
    ]


def _recommendations(report: dict[str, Any]) -> list[str]:
    recs = [r for r in report["recommendations"] if r["status"] == "proposed"]
    if not recs:
        return ["", "Recommendations: none. The numbers do not support a change."]
    out = ["", "Recommendations (each needs your decision on the Growth tab):"]
    for i, r in enumerate(recs, 1):
        evidence = "; ".join(f"{e['label']} {e['value']}" for e in r["evidence"][:3])
        out.append(f"{i}. {r['title']}")
        out.append(f"   Evidence: {evidence or 'a data gap: ' + '; '.join(r['data_gaps'])}")
        out.append(f"   Expected: {r['expected_effect']}")
        out.append(f"   Cost: Rs {Decimal(r['cost']):,.2f}. Risk: {r['risk']}")
    return out


def _budget(report: dict[str, Any]) -> list[str]:
    b = report["budget"]
    return [
        "",
        f"Budget this month: Rs {b['spent']} of Rs {b['ceiling']} used, Rs {b['remaining']} "
        f"left. Paid advertising: {b['paid_ads']}.",
    ]


def _fit(text: str) -> str:
    if len(text) <= TELEGRAM_LIMIT:
        return text
    return text[: TELEGRAM_LIMIT - 40].rstrip() + "\n... (the rest is on the Growth tab)"

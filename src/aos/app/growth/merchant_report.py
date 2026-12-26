"""The Google Shopping part of Kabir's report, as a block and as text.

Every figure is from the `Merchant` read; unknown reads "not available". The counts are for the
product feed sent to Google, not for the shop, and Merchant data lags: the caution lines say so.
"""

from __future__ import annotations

from typing import Any

from aos.app.growth.merchant import NOT_CONNECTED
from aos.domain.growth.merchant import DESTINATIONS, Merchant

TOP_ISSUES_SHOWN = 4
LAGS = "Merchant Center data lags the shop by a day or more, so a status here can be out of date."
FEED_NOT_SHOP = (
    "These counts are for the product feed Google holds, not for the shop: a product can be on "
    "sale in the shop and missing or refused here, and the reverse."
)
NO_SALES = (
    "Impressions and clicks are on Google surfaces only; they are not visits or orders, and "
    "Merchant data does not say what any of them sold."
)


def merchant_cautions(m: Merchant) -> list[str]:
    if not m.ok:
        return []
    out = [LAGS, FEED_NOT_SHOP]
    if m.other_feeds:
        out.append(
            f"{m.other_feeds:,} more products in the same Merchant account point at another site "
            "and are left out of every count here."
        )
    if not m.complete:
        out.append("The product read did not reach the end, so every count here is partial.")
    if m.performance is not None:
        out.append(NO_SALES)
    return out


def merchant_block(m: Merchant) -> dict[str, Any]:
    if not m.ok:
        return {"ok": False, "note": NOT_CONNECTED, "gaps": list(m.gaps)}
    return {
        "ok": True,
        "account": m.account,
        "products": m.products,
        "shop_published": m.shop_published,
        "vs_published": m.vs_published,
        "other_feeds": m.other_feeds,
        "complete": m.complete,
        "destinations": [
            {
                "key": key,
                "label": label,
                "approved": d.approved,
                "pending": d.pending,
                "disapproved": d.disapproved,
                "not_listed": d.not_listed,
            }
            for key, label in DESTINATIONS
            if (d := m.destinations.get(key)) is not None
        ],
        "issues": [
            {
                "code": i.code,
                "description": i.description,
                "severity": i.severity,
                "count": i.count,
                "examples": list(i.examples),
            }
            for i in m.issues
        ],
        "mismatch_products": m.mismatch_products if m.complete else None,
        "performance": (
            None
            if m.performance is None
            else {
                "period": m.performance.period,
                "impressions": m.performance.impressions,
                "clicks": m.performance.clicks,
                "ctr": None if m.performance.ctr_pct is None else f"{m.performance.ctr_pct}%",
                "top": [
                    {
                        "offer_id": r.offer_id,
                        "title": r.title,
                        "impressions": r.impressions,
                        "clicks": r.clicks,
                        "ctr": f"{r.ctr_pct}%",
                    }
                    for r in m.performance.top
                ],
            }
        ),
        "performance_note": m.performance_note,
        "cautions": merchant_cautions(m),
    }


def merchant_lines(block: dict[str, Any] | None) -> list[str]:
    """Telegram text. `None` means the section is not part of this report at all."""
    if block is None:
        return []
    if not block["ok"]:
        return ["", f"Google Shopping: {block['note']}"]
    out = ["", "Google Shopping (Merchant Center feed):"]
    shop = block["shop_published"]
    gap = block["vs_published"]
    out.append(
        f"Products in the feed: {block['products']:,}"
        + ("" if block["complete"] else " (partial)")
        + (
            ""
            if shop is None
            else f"; the shop says {shop:,} are published ({gap:+,} difference)"
        )
    )
    for d in block["destinations"]:
        out.append(
            f"- {d['label']}: {d['approved']:,} approved, {d['pending']:,} pending, "
            f"{d['disapproved']:,} disapproved ({d['not_listed']:,} not listed there)"
        )
    if block["issues"]:
        out.append("Top issues Google reports:")
        for i in block["issues"][:TOP_ISSUES_SHOWN]:
            out.append(
                f"- {i['description']} [{i['severity']}]: {i['count']:,} products"
                f" (e.g. {', '.join(i['examples'][:2])})"
            )
    perf = block["performance"]
    if perf is None:
        out.append(f"Performance: {block['performance_note']}")
    else:
        out.append(
            f"Performance, {perf['period']}: {perf['impressions']:,} impressions, "
            f"{perf['clicks']:,} clicks, CTR {perf['ctr'] or 'not available'}"
        )
        out += [
            f"- {r['title'][:45]}: {r['impressions']:,} impr, {r['clicks']:,} clicks, CTR {r['ctr']}"
            for r in perf["top"][:2]
        ]
    out += ["What the data cannot say:", *[f"- {c}" for c in block["cautions"]]]
    return out

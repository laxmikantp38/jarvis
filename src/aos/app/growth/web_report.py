"""The web part of Kabir's report: traffic, conversion, funnel and search, as a block and as text.

Every figure is from the `Web` read; unknown reads "not available". Rates worked out from GA4 are
labelled estimated, and a small sample is called too thin instead of being presented as a finding.
"""

from __future__ import annotations

from typing import Any

from aos.domain.growth.web import (
    FUNNEL_LABELS,
    LOW_CTR_PCT,
    MIN_IMPRESSIONS,
    MIN_ORDERS,
    MIN_SESSIONS,
    SearchRow,
    Web,
)

TOP = 8
DATA_QUALITY = (
    "Google Analytics only sees visitors who accepted analytics cookies, and never staff or "
    "localhost, so its sessions are fewer than the real visits. Every rate worked out from them "
    "is an estimate."
)
NOT_CONNECTED = (
    "Google Analytics and Search Console are not connected, so there is no traffic, visit-to-order "
    "or search data. Nothing is estimated."
)


def _row(r: SearchRow) -> dict[str, Any]:
    return {
        "key": r.key,
        "clicks": r.clicks,
        "impressions": r.impressions,
        "ctr": f"{r.ctr_pct}%",
        "position": str(r.position),
    }


def web_block(web: Web) -> dict[str, Any]:
    total = web.sessions or 0
    conversion = web.conversion_pct
    cautions: list[str] = []
    if web.ga4_ok and web.sessions_thin:
        cautions.append(
            f"Too thin: {web.sessions or 0} sessions (the bar is {MIN_SESSIONS}); no channel or funnel conclusion is drawn."
        )
    if web.ga4_ok and conversion is not None and web.conversion_thin:
        cautions.append(
            f"Visit-to-order rate is too thin to judge: {web.orders_same_period} orders on "
            f"{web.sessions} sessions (the bars are {MIN_ORDERS} orders and {MIN_SESSIONS} sessions)."
        )
    totals = web.search_totals()
    if web.search_ok and totals is not None and totals[1] < MIN_IMPRESSIONS:
        cautions.append(f"Search data is too thin: {totals[1]} impressions in the period.")
    return {
        "connected": web.connected,
        "ga4_ok": web.ga4_ok,
        "search_ok": web.search_ok,
        "ga4_period": web.ga4_period,
        "search_period": web.search_period,
        "sessions": web.sessions,
        "users": web.users,
        "channels": [
            {
                "source_medium": c.source_medium,
                "sessions": c.sessions,
                "users": c.users,
                "share": f"{c.sessions * 100 / total:.1f}%" if total else "not available",
            }
            for c in web.channels[:TOP]
        ],
        "landing": [{"page": p.page, "sessions": p.sessions} for p in web.landing[:TOP]],
        "funnel": [
            {
                "event": s.event,
                "label": FUNNEL_LABELS[s.event],
                "count": s.count,
                "drop": None if s.drop_pct is None else f"{s.drop_pct}%",
            }
            for s in web.funnel()
        ],
        "conversion": {
            "pct": None if conversion is None else f"{conversion}%",
            "basis": "estimated",
            "orders": web.orders_same_period,
            "thin": web.conversion_thin,
        },
        "queries": [
            _row(q) for q in sorted(web.queries, key=lambda q: q.clicks, reverse=True)[:TOP]
        ],
        "pages": [_row(p) for p in sorted(web.pages, key=lambda p: p.clicks, reverse=True)[:TOP]],
        "low_ctr_pages": [_row(p) for p in web.low_ctr_pages()[:TOP]],
        "opportunities": [_row(q) for q in web.opportunity_queries()[:TOP]],
        "cautions": cautions,
        "data_quality": DATA_QUALITY if web.ga4_ok else "",
    }


def web_lines(block: dict[str, Any] | None) -> list[str]:
    """Telegram text for the web part."""
    if block is None or not block["connected"]:
        return ["", f"Traffic and search: {NOT_CONNECTED}"]
    out: list[str] = [""]
    if block["ga4_ok"]:
        conv = block["conversion"]
        rate = conv["pct"] or "not available"
        out += [
            f"Traffic, last 28 days ({block['ga4_period']}): {block['sessions']:,} sessions "
            f"(consented visitors only).",
            f"Visit-to-order conversion [estimated]: {rate}"
            + (" - too thin to judge" if conv["thin"] else "")
            + f" ({conv['orders'] if conv['orders'] is not None else 'orders not available'} orders).",
        ]
        out += [
            f"- {c['source_medium']}: {c['sessions']:,} ({c['share']})"
            for c in block["channels"][:5]
        ]
        if block["funnel"]:
            out.append(
                "Funnel: "
                + " > ".join(
                    f"{s['label']} {s['count']:,}" + (f" (-{s['drop']})" if s["drop"] else "")
                    for s in block["funnel"]
                )
            )
    if block["search_ok"]:
        out += ["", f"Search ({block['search_period']}, India):"]
        out += [
            f'- "{q["key"]}": {q["clicks"]} clicks, {q["impressions"]:,} impr, CTR {q["ctr"]}, pos {q["position"]}'
            for q in block["queries"][:3]
        ]
        if block["low_ctr_pages"]:
            out.append(f"Pages seen often but clicked under {LOW_CTR_PCT}%:")
            out += [
                f"- {p['key']}: {p['impressions']:,} impr, CTR {p['ctr']}"
                for p in block["low_ctr_pages"][:3]
            ]
        if block["opportunities"]:
            out.append("Queries ranking 8-20 (SEO opportunities):")
            out += [
                f'- "{q["key"]}": pos {q["position"]}, {q["impressions"]:,} impr'
                for q in block["opportunities"][:3]
            ]
    out += ["", *[f"Note: {c}" for c in block["cautions"]]]
    if block["ga4_ok"]:
        out.append(f"Data quality: {block['data_quality']}")
    return out

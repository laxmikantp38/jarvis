"""The decision process, as code: from verified numbers to recommendations, and what it cannot say.

Plain rules, no model. Each rule fires only when the numbers it needs are really there, copies
those numbers into the recommendation as evidence, and states its expected effect and risk in
words. Where data is missing or too thin the advisor says so (`cautions`) instead of guessing,
and it never proposes spending: money only ever moves through `growth.spend` and his approval.

Thresholds are named constants so the owner can read and argue with them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from aos.domain.growth.recommendation import (
    Evidence,
    Kind,
    Recommendation,
    recommendation_id,
)
from aos.domain.growth.snapshot import MIN_CHECKOUTS, MIN_ORDERS, ProductRow, Snapshot
from aos.domain.growth.merchant import MISMATCH_ABOVE_PCT
from aos.domain.growth.web import MIN_IMPRESSIONS

CHECKOUT_LEAK_BELOW_PCT = Decimal(50)
ATTRIBUTION_BELOW_PCT = Decimal(80)
UNAVAILABLE_ABOVE_PCT = Decimal(25)
MARGIN_BELOW_PCT = Decimal(20)
CONTENT_PICKS = 3


@dataclass(frozen=True)
class Assessment:
    recommendations: tuple[Recommendation, ...]
    cautions: tuple[str, ...]
    """What the data cannot support, said plainly; shown above the recommendations."""


class _Facts:
    """The snapshot's shown values, from which evidence is copied (never typed in)."""

    def __init__(self, metrics: dict[str, str]) -> None:
        self._metrics = metrics

    def ev(self, name: str, label: str, basis: str = "actual") -> Evidence | None:
        return Evidence(name, label, self._metrics[name], basis) if name in self._metrics else None

    @staticmethod
    def pack(*items: Evidence | None) -> tuple[Evidence, ...]:
        return tuple(i for i in items if i is not None)


Ev = Callable[..., Evidence | None]
Pack = Callable[..., tuple[Evidence, ...]]


def assess(snapshot: Snapshot, now: datetime) -> Assessment:
    if not snapshot.available:
        return Assessment((_no_data(snapshot, now),), ())
    facts = _Facts(snapshot.metrics())
    ev, pack = facts.ev, facts.pack
    recs: list[Recommendation] = []
    cautions: list[str] = []

    if snapshot.thin:
        have = snapshot.orders_counted
        cautions.append(
            "Too few orders to judge: "
            + ("the order count could not be read" if have is None else f"{have} counted")
            + f" in the period (the bar is {MIN_ORDERS}). The product lists are a record, not a "
            "trend; no price, product or channel conclusion is drawn from them."
        )
    leak = _checkout(snapshot, ev, pack, now, cautions)
    recs += [leak] if leak else []
    attribution = _attribution(snapshot, ev, pack, now, cautions)
    recs += [attribution] if attribution else []
    recs += _catalogue(snapshot, ev, pack, now, cautions)
    recs += _margin(snapshot, ev, pack, now, cautions)
    recs += _seo(snapshot, ev, pack, now, cautions)
    recs += _merchant(snapshot, ev, pack, now, cautions)
    recs += _content(snapshot, now, cautions)
    if snapshot.margin is not None and snapshot.margin.contribution.basis.value != "actual":
        cautions.append(
            f"Margin is {snapshot.margin.contribution.basis.value}, not actual: the shop does "
            "not store gateway fees, a supplier's own shipping or return costs, so the real "
            "margin is lower than shown."
        )
    return Assessment(tuple(recs), tuple(cautions))


def _no_data(snapshot: Snapshot, now: datetime) -> Recommendation:
    return Recommendation(
        id=recommendation_id(Kind.DATA, "business-api"),
        kind=Kind.DATA,
        title="Get the Business API answering before any growth decision",
        action=(
            "Store the Business API key in the keychain (aos / bi_api_key_ghumr) and check that "
            "the server has BI_API_KEY_SHA256 and the read-only database role set up."
        ),
        evidence=(),
        data_gaps=(snapshot.reason or "the Business API could not be read",),
        expected_effect="Reports start carrying real revenue, orders, products and margin.",
        risk="None: reading a key and a setting. Nothing is changed on the shop.",
        created_at=now,
    )


def _checkout(
    s: Snapshot, ev: Ev, pack: Pack, now: datetime, cautions: list[str]
) -> Recommendation | None:
    if s.checkouts is None or s.placed_pct is None:
        cautions.append("The checkout funnel could not be read, so conversion is unknown.")
        return None
    if s.checkouts < MIN_CHECKOUTS:
        cautions.append(
            f"Only {s.checkouts} checkouts in the period (the bar is {MIN_CHECKOUTS}): the "
            "checkout conversion rate is not a finding yet."
        )
        return None
    if s.placed_pct >= CHECKOUT_LEAK_BELOW_PCT:
        return None
    return Recommendation(
        id=recommendation_id(Kind.CHECKOUT, "leak"),
        kind=Kind.CHECKOUT,
        title="Find why checkouts do not become orders before sending more visitors",
        action=(
            "Read the failed-payment and cancellation reasons for the period (Admin > Errors and "
            "Orders), fix the largest cause, then re-measure the funnel on the next report."
        ),
        evidence=pack(
            ev("funnel.checkouts", "Checkouts started"),
            ev("funnel.placed", "Became paid orders"),
            ev("funnel.placed_pct", "Checkout to order rate"),
            ev("payment.failed_attempts", "Failed payment attempts"),
            ev("cancellations", "Cancelled orders"),
        ),
        expected_effect=(
            "More started checkouts end as paid orders, so any later traffic work is not wasted "
            "on a leaking checkout."
        ),
        risk="Low: reading and fixing; no spend. The fix itself goes through QA like any change.",
        created_at=now,
    )


def _attribution(
    s: Snapshot, ev: Ev, pack: Pack, now: datetime, cautions: list[str]
) -> Recommendation | None:
    if s.attributed_pct is None or not s.orders_counted:
        cautions.append("No counted orders, so traffic-source attribution cannot be judged.")
        return None
    if s.attributed_pct >= ATTRIBUTION_BELOW_PCT:
        return None
    return Recommendation(
        id=recommendation_id(Kind.ATTRIBUTION, "unknown-source"),
        kind=Kind.ATTRIBUTION,
        title="Too many orders have no known source: check source capture",
        action=(
            "Check the first-party source cookie on the live checkout (utm, referrer) with a "
            "tagged test visit, and fix what loses it."
        ),
        evidence=pack(
            ev("traffic.attributed_pct", "Orders with a known source"),
            ev("orders.counted", "Orders counted"),
        ),
        expected_effect=(
            "Each sale can be tied to a post or channel, which is what any later decision on "
            "where to put effort needs."
        ),
        risk="Low: a tagged test visit and a read of the cookie. No spend.",
        created_at=now,
    )


def _catalogue(
    s: Snapshot, ev: Ev, pack: Pack, now: datetime, cautions: list[str]
) -> list[Recommendation]:
    """Fires on the unbuyable share from /stock (supplier freshness applied), never on raw stock."""
    span = None if s.stock is None else s.stock.unavailable_range()
    if span is None:
        if s.unavailable_share() is not None:
            cautions.append(
                "The stock counts (supplier freshness rule) could not be read, so how many "
                "published products can really be bought is unknown; no catalogue "
                "recommendation is made from raw stock counts."
            )
        return []
    low, high = span
    if low < UNAVAILABLE_ABOVE_PCT:
        return []
    return [
        Recommendation(
            id=recommendation_id(Kind.CATALOGUE, "unavailable"),
            kind=Kind.CATALOGUE,
            title="A large share of published products cannot be bought right now",
            action=(
                "Review the supplier feeds behind the unavailable products (their data is stale, "
                "so the shop shows them as unavailable): re-sync or restock, hide, or drop them, "
                "and keep promotion to products that can be bought."
            ),
            evidence=pack(
                ev("products.unbuyable_range", "Published products that cannot be bought (stale supplier data)"),
                ev("stock.sellable_min", "Buyable if every supplier must be fresh within 48 hours"),
                ev("stock.sellable_max", "Buyable if every supplier may be up to 7 days old"),
                ev("products.total", "Published products"),
            ),
            expected_effect=(
                "Visitors land on products they can buy; content is not spent on products that "
                "show as unavailable. The real share lies within the range: the API cannot tell "
                "API suppliers from CSV suppliers."
            ),
            risk="Low to medium: hiding a product removes its page from search until restocked.",
            created_at=now,
        )
    ]


def _margin(
    s: Snapshot, ev: Ev, pack: Pack, now: datetime, cautions: list[str]
) -> list[Recommendation]:
    m = s.margin
    if m is None:
        return []
    if not m.contribution.known or m.contribution_pct is None or not s.orders_completed:
        cautions.append("No completed order in the period, so there is no margin to judge.")
        return []
    if m.contribution_pct >= MARGIN_BELOW_PCT:
        return []
    if s.thin:
        cautions.append(
            f"Margin is {m.contribution_pct:.1f}% on {s.orders_completed} completed orders: too "
            "few to recommend a price change, so none is made."
        )
        return []
    return [
        Recommendation(
            id=recommendation_id(Kind.MARGIN, "low"),
            kind=Kind.MARGIN,
            title="Contribution margin looks thin: review prices on the products that sold",
            action=(
                "Compare the price and supplier cost of the products that sold; raise a price or "
                "drop a supplier where the cost leaves too little."
            ),
            evidence=pack(
                ev("margin.pct", "Contribution margin", m.contribution.basis.value),
                ev("orders.completed", "Completed orders"),
            ),
            data_gaps=m.missing,
            expected_effect=(
                "A higher share of each sale is kept; the true margin is lower than shown because "
                "the listed costs are not stored."
            ),
            risk="Medium: a higher price can lower conversion, and the sample may be small.",
            created_at=now,
        )
    ]


MISSING_FIELD = (
    "availability.sellable_variants_min / sellable_variants_max (on-sale variants whose supplier "
    "mapping was verified within 48 hours / 7 days), or availability.oldest_mapping_synced_at"
)


def _all_buyable(s: Snapshot) -> bool:
    """True only when /stock proves every published product is buyable even on the strict window."""
    return s.stock is not None and s.stock.published > 0 and s.stock.sellable_min >= s.stock.published


def _content(s: Snapshot, now: datetime, cautions: list[str]) -> list[Recommendation]:
    """Proposals to the Social Media & Content Manager: buyable, good-margin, never sold.

    A product is picked only when it is certainly buyable: its own `sellable_variants_min` is above
    zero (a variant on sale whose supplier synced within 48 hours). Products that are only possibly
    buyable (7 day window) or not buyable are left out and counted. When the API sends no such
    field, nothing is picked unless /stock proves every published product is buyable.
    """
    listed = s.published()
    known = any(p.freshness_known for p in listed)
    if not known and not _all_buyable(s):
        if any(_promotable(p) for p in listed):
            cautions.append(
                "Cannot pick products to feature yet: the Business API does not say which "
                "products are buyable (its in-stock counts ignore the supplier freshness rule "
                f"and /stock gives counts only). Missing field: {MISSING_FIELD}."
            )
        return []
    candidates = [p for p in listed if _promotable(p)]
    if known:
        eligible = [p for p in candidates if p.certainly_buyable]
        possibly = sum(1 for p in candidates if p.possibly_buyable)
        unknown = sum(1 for p in candidates if not p.freshness_known)
        gone = len(candidates) - len(eligible) - possibly - unknown
    else:
        eligible, possibly, unknown, gone = candidates, 0, 0, 0
    picks = sorted(eligible, key=lambda p: p.margin_max or Decimal(0), reverse=True)[:CONTENT_PICKS]
    excluded = possibly + unknown + gone
    if excluded:
        cautions.append(
            f"{excluded} in-stock, unsold products were left out of the feature list because they "
            f"are not certainly buyable: {possibly} only inside the 7 day supplier window, {gone} "
            f"with no variant verified in 7 days, {unknown} with no freshness data."
        )
    if not picks:
        return []
    evidence = tuple(
        Evidence(
            f"product:{p.slug}",
            f"{p.title[:60]}: best margin per unit, certainly buyable, no sale in the period",
            f"Rs {p.margin_max:,.2f}",
            "actual",
        )
        for p in picks
        if p.margin_max is not None
    ) + (
        (
            Evidence(
                "products.excluded_not_certain",
                "In-stock unsold products left out (not certainly buyable)",
                f"{excluded} of {len(candidates)}",
                "actual",
            ),
        )
        if known
        else ()
    )
    return [
        Recommendation(
            id=recommendation_id(Kind.CONTENT, "feature-in-stock"),
            kind=Kind.CONTENT,
            title="Feature buyable products that earn the most per sale",
            action=(
                "Ask the Social Media & Content Manager to plan posts for these products: "
                + ", ".join(p.slug for p in picks)
                + ". Her own approval flow still applies to every post."
            ),
            evidence=evidence,
            delegate_to="manager",
            expected_effect=(
                "These products get seen. Whether they sell is not known: there is no sales "
                "history for them in the period, so this is a test, not a forecast."
            ),
            risk="Low: content only, no spend. It uses the manager's time and her existing approvals.",
            created_at=now,
        )
    ]


def _promotable(p: ProductRow) -> bool:
    return p.in_stock_variants > 0 and p.units_sold == 0 and (p.margin_max or 0) > 0


def _seo(s: Snapshot, ev: Ev, pack: Pack, now: datetime, cautions: list[str]) -> list[Recommendation]:
    """Search Console findings: queries close to page one, and pages shown but rarely clicked."""
    web = s.web
    if web is None or not web.search_ok:
        return []
    totals = web.search_totals()
    if totals is None or totals[1] < MIN_IMPRESSIONS:
        cautions.append(
            "Search data is too thin to recommend anything: "
            f"{0 if totals is None else totals[1]} impressions in the period."
        )
        return []
    out: list[Recommendation] = []
    if web.opportunity_queries():
        out.append(
            Recommendation(
                id=recommendation_id(Kind.SEO, "queries-8-20"),
                kind=Kind.SEO,
                title="Some searches rank just off page one: strengthen the pages that answer them",
                action=(
                    "Take the queries ranking 8-20 in the report and improve the page each one "
                    "lands on: a clearer title, a headline that uses the words people search, "
                    "more helpful copy. Ask the Social Media & Content Manager to draft the text."
                ),
                evidence=pack(
                    ev("seo.opportunity_queries", "Queries ranking 8-20"),
                    ev("seo.impressions", "Search impressions"),
                ),
                expected_effect=(
                    "A move onto page one earns far more clicks from searches that already show "
                    "the site."
                ),
                risk="Low: copy changes on our own pages; rankings can also move down.",
                created_at=now,
                delegate_to="manager",
            )
        )
    if web.low_ctr_pages():
        out.append(
            Recommendation(
                id=recommendation_id(Kind.SEO, "low-ctr-pages"),
                kind=Kind.SEO,
                title="Pages seen in search but rarely clicked: rewrite their titles and descriptions",
                action=(
                    "Rewrite the search title and description of the pages listed as low "
                    "click-through, then compare their rate after a few weeks."
                ),
                evidence=pack(
                    ev("seo.low_ctr_pages", "Pages with many impressions and a low click rate"),
                    ev("seo.clicks", "Search clicks"),
                ),
                expected_effect="More of the people who already see the page click through to it.",
                risk="Low: a title change can also lower a ranking that was working.",
                created_at=now,
            )
        )
    return out


def _merchant(
    s: Snapshot, ev: Ev, pack: Pack, now: datetime, cautions: list[str]
) -> list[Recommendation]:
    """Google Shopping feed findings. Kabir only reads: fixing the feed or the shop is not his job."""
    m = s.merchant
    if m is None:
        return []
    if not m.ok:
        cautions.append(
            "Google Merchant Center could not be read, so nothing is said about the Shopping feed."
        )
        return []
    if not m.complete:
        cautions.append(
            "The Merchant product read is partial, so no Shopping feed recommendation is made."
        )
        return []
    out: list[Recommendation] = []
    if m.disapproved_any > 0:
        worst = ", ".join(f"{i.description} ({i.count})" for i in m.severe_issues[:3])
        out.append(
            Recommendation(
                id=recommendation_id(Kind.MERCHANT, "disapproved"),
                kind=Kind.MERCHANT,
                title="Some products are disapproved in Google Shopping: fix the cause in the feed",
                action=(
                    "Open Merchant Center > Products > Needs attention, look at the example "
                    "offer ids in the report, and fix what Google names"
                    + (f" (the main ones: {worst})" if worst else "")
                    + ". The feed and the product data are the shop's to change; Kabir only reads them."
                ),
                evidence=pack(
                    ev("merchant.shopping_ads.disapproved", "Disapproved for Shopping ads"),
                    ev("merchant.free_listings.disapproved", "Disapproved for free listings"),
                    ev("merchant.products", "Products in the feed"),
                ),
                expected_effect=(
                    "Disapproved products cannot show on Google at all; each one fixed can start "
                    "to show. Whether it then gets clicks or sells is not known."
                ),
                risk="Low: reading and fixing product data. No spend, and paid advertising stays off.",
                created_at=now,
            )
        )
    pct = m.mismatch_pct
    if pct is not None and pct >= MISMATCH_ABOVE_PCT:
        out.append(_mismatch(ev, pack, now))
    return out


def _mismatch(ev: Ev, pack: Pack, now: datetime) -> Recommendation:
    return Recommendation(
        id=recommendation_id(Kind.MERCHANT, "mismatch"),
        kind=Kind.MERCHANT,
        title="Google keeps correcting availability and price in the feed: check for stale supplier data",
        action=(
            "Compare the products Google flags for a mismatched availability or price with the "
            "products the shop cannot sell because their supplier data is stale. If they are the "
            "same products, the shop should stop listing them (hide or unpublish) so the feed "
            "stops carrying them; that is a shop change for the owner or engineering, not for Kabir."
        ),
        evidence=pack(
            ev("merchant.mismatch_products", "Products Google corrected for availability or price"),
            ev("merchant.mismatch_pct", "Share of the feed"),
            ev("products.unbuyable_range", "Published products the shop cannot sell (stale supplier data)"),
            ev("merchant.vs_published", "Feed products minus published products"),
        ),
        data_gaps=(
            "Merchant does not say why the page and the feed differed; stale supplier data is a "
            "likely cause, not a proven one",
        ),
        expected_effect=(
            "A feed that lists products nobody can buy gets availability and price mismatches, "
            "and repeated ones can lead to disapproval. Removing unbuyable products from the feed "
            "should reduce them; by how much is not known."
        ),
        risk="Low to medium: hiding a product removes it from search and from Shopping until restocked.",
        created_at=now,
    )


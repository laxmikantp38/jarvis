"""What Google Analytics 4 and Search Console say about ghumr.in, as plain facts and rules.

Every part that could not be read is None / empty and `gaps` says why; nothing is guessed. GA4
only sees visitors who accepted analytics cookies and never staff or localhost, so its sessions
are a floor and every rate worked out from them is labelled estimated. Thresholds are named
constants so the owner can read and argue with them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

MIN_SESSIONS = 100
"""Fewer GA4 sessions than this is too thin to call a conversion rate a finding."""
MIN_ORDERS = 30
"""Fewer orders than this is too thin for a visit-to-order rate."""
MIN_IMPRESSIONS = 100
"""A page or query needs this many impressions before its click-through rate means anything."""
LOW_CTR_PCT = Decimal(2)
"""A page that shows in search but is clicked less than this is a title / description problem."""
OPPORTUNITY_FROM, OPPORTUNITY_TO = Decimal(8), Decimal(20)
"""Queries ranking here are close enough to page one to be worth work."""
OPPORTUNITY_MIN_IMPRESSIONS = 20
FUNNEL = ("view_item", "add_to_cart", "begin_checkout", "purchase")
FUNNEL_LABELS = {
    "view_item": "Viewed a product",
    "add_to_cart": "Added to bag",
    "begin_checkout": "Began checkout",
    "purchase": "Purchased",
}


@dataclass(frozen=True, slots=True)
class Channel:
    source_medium: str
    sessions: int
    users: int


@dataclass(frozen=True, slots=True)
class LandingPage:
    page: str
    sessions: int


@dataclass(frozen=True, slots=True)
class SearchRow:
    key: str
    """The query or the page address."""
    clicks: int
    impressions: int
    ctr_pct: Decimal
    position: Decimal


@dataclass(frozen=True, slots=True)
class FunnelStep:
    event: str
    count: int
    drop_pct: Decimal | None
    """Share lost since the step before; None for the first step or when that step is 0."""


@dataclass(frozen=True, slots=True)
class Web:
    """One 28-day read of both sources. `ga4_ok` / `search_ok` say which half is real."""

    ga4_ok: bool = False
    search_ok: bool = False
    ga4_period: str = ""
    search_period: str = ""
    sessions: int | None = None
    users: int | None = None
    channels: tuple[Channel, ...] = ()
    landing: tuple[LandingPage, ...] = ()
    events: dict[str, int] = field(default_factory=dict)
    queries: tuple[SearchRow, ...] = ()
    pages: tuple[SearchRow, ...] = ()
    orders_same_period: int | None = None
    """Business API orders over the same 28 days (test orders already left out)."""
    gaps: list[str] = field(default_factory=list)

    @property
    def connected(self) -> bool:
        return self.ga4_ok or self.search_ok

    @property
    def sessions_thin(self) -> bool:
        return self.sessions is None or self.sessions < MIN_SESSIONS

    @property
    def conversion_thin(self) -> bool:
        return (
            self.sessions_thin
            or self.orders_same_period is None
            or self.orders_same_period < MIN_ORDERS
        )

    @property
    def conversion_pct(self) -> Decimal | None:
        """Estimated visit-to-order rate: orders / consented sessions. Never exact."""
        if not self.sessions or self.orders_same_period is None:
            return None
        return (Decimal(self.orders_same_period) * 100 / Decimal(self.sessions)).quantize(
            Decimal("0.01")
        )

    def funnel(self) -> tuple[FunnelStep, ...]:
        steps: list[FunnelStep] = []
        before: int | None = None
        for event in FUNNEL:
            if event not in self.events:
                continue
            count = self.events[event]
            drop = None
            if before:
                drop = ((Decimal(before) - Decimal(count)) * 100 / Decimal(before)).quantize(
                    Decimal("0.1")
                )
            steps.append(FunnelStep(event, count, drop))
            before = count
        return tuple(steps)

    def low_ctr_pages(self) -> tuple[SearchRow, ...]:
        found = (
            p for p in self.pages if p.impressions >= MIN_IMPRESSIONS and p.ctr_pct < LOW_CTR_PCT
        )
        return tuple(sorted(found, key=lambda p: p.impressions, reverse=True))

    def opportunity_queries(self) -> tuple[SearchRow, ...]:
        found = (
            q
            for q in self.queries
            if OPPORTUNITY_FROM <= q.position <= OPPORTUNITY_TO
            and q.impressions >= OPPORTUNITY_MIN_IMPRESSIONS
        )
        return tuple(sorted(found, key=lambda q: q.impressions, reverse=True))

    def search_totals(self) -> tuple[int, int] | None:
        """(clicks, impressions) over the queries read; None when Search Console is not read."""
        if not self.search_ok:
            return None
        return sum(q.clicks for q in self.queries), sum(q.impressions for q in self.queries)

    def metrics(self) -> dict[str, str]:
        """name -> shown value, for the evidence table. Only known values appear."""
        out: dict[str, str] = {}
        if self.sessions is not None:
            out["web.sessions"] = f"{self.sessions:,}"
        if self.users is not None:
            out["web.users"] = f"{self.users:,}"
        if self.conversion_pct is not None:
            out["web.conversion_pct"] = f"{self.conversion_pct}%"
        for step in self.funnel():
            out[f"web.funnel.{step.event}"] = f"{step.count:,}"
        totals = self.search_totals()
        if totals is not None:
            out["seo.clicks"], out["seo.impressions"] = f"{totals[0]:,}", f"{totals[1]:,}"
            out["seo.low_ctr_pages"] = str(len(self.low_ctr_pages()))
            out["seo.opportunity_queries"] = str(len(self.opportunity_queries()))
        return out

"""What Google Merchant Center says about the product feed behind Google Shopping, as plain facts.

Everything here is about the feed (the products the shop sent to Google), not about the shop's
own catalogue or its sales. A part that could not be read is empty or None and `gaps` says why;
nothing is guessed. Merchant data lags the shop, so a status can be a day or two old.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

DESTINATIONS = (("SHOPPING_ADS", "Shopping ads"), ("FREE_LISTINGS", "Free listings"))
"""The two places Kabir reports on; Merchant also has video and demand-gen surfaces."""
DISAPPROVED = "DISAPPROVED"
DEMOTED = "DEMOTED"
MISMATCH_CODES = ("availability_updated", "price_updated")
"""Google's own notes that the landing page said something different from the feed."""
MISMATCH_ABOVE_PCT = Decimal(5)
"""Mismatched products above this share of the feed is a finding, not noise."""
EXAMPLES = 5
TOP_ISSUES = 8


@dataclass(frozen=True, slots=True)
class DestinationCounts:
    approved: int = 0
    pending: int = 0
    disapproved: int = 0
    not_listed: int = 0
    """Products in the feed that this destination does not list at all (not a refusal)."""


@dataclass(frozen=True, slots=True)
class IssueGroup:
    code: str
    description: str
    severity: str
    count: int
    examples: tuple[str, ...] = ()
    """Up to five offer ids, so a person can open them in Merchant Center."""


@dataclass(frozen=True, slots=True)
class PerfRow:
    offer_id: str
    title: str
    impressions: int
    clicks: int
    ctr_pct: Decimal


@dataclass(frozen=True, slots=True)
class Performance:
    period: str
    impressions: int
    clicks: int
    top: tuple[PerfRow, ...] = ()

    @property
    def ctr_pct(self) -> Decimal | None:
        if self.impressions <= 0:
            return None
        return (Decimal(self.clicks) * 100 / Decimal(self.impressions)).quantize(Decimal("0.01"))


@dataclass(frozen=True, slots=True)
class Merchant:
    """One read of the account. `ok` says the feed was read at all."""

    ok: bool = False
    account: str = ""
    products: int | None = None
    """Products in the feed that point at the shop (all of them when no shop address is known)."""
    other_feeds: int = 0
    """Products in the same account that point at another site; not counted above."""
    read: int = 0
    complete: bool = True
    """False when the page cap stopped the read before the last product."""
    shop_published: int | None = None
    """What the Business API says is published, to put next to `products`."""
    destinations: dict[str, DestinationCounts] = field(default_factory=dict)
    issues: tuple[IssueGroup, ...] = ()
    performance: Performance | None = None
    performance_note: str = ""
    """Why there is no performance figure (refused, no data, not read), in words."""
    gaps: list[str] = field(default_factory=list)

    @property
    def vs_published(self) -> int | None:
        """Feed products minus published products; negative means the shop has more than the feed."""
        if self.products is None or self.shop_published is None:
            return None
        return self.products - self.shop_published

    @property
    def disapproved_any(self) -> int:
        return max((d.disapproved for d in self.destinations.values()), default=0)

    @property
    def mismatch_products(self) -> int:
        """Products Google corrected because the page and the feed disagreed (the largest of the two)."""
        counts = [i.count for i in self.issues if i.code in MISMATCH_CODES]
        return max(counts, default=0)

    @property
    def mismatch_pct(self) -> Decimal | None:
        if not self.products or not self.complete:
            return None
        return (Decimal(self.mismatch_products) * 100 / Decimal(self.products)).quantize(
            Decimal("0.1")
        )

    @property
    def severe_issues(self) -> tuple[IssueGroup, ...]:
        return tuple(i for i in self.issues if i.severity in {DISAPPROVED, DEMOTED})

    def metrics(self) -> dict[str, str]:
        """name -> shown value, for the evidence table. Only known values appear."""
        if not self.ok:
            return {}
        out: dict[str, str] = {}
        if self.products is not None:
            out["merchant.products"] = f"{self.products:,}"
        if self.shop_published is not None:
            out["merchant.shop_published"] = f"{self.shop_published:,}"
        gap = self.vs_published
        if gap is not None:
            out["merchant.vs_published"] = f"{gap:+,}"
        for key, _label in DESTINATIONS:
            d = self.destinations.get(key)
            if d is not None:
                name = key.lower()
                out[f"merchant.{name}.approved"] = f"{d.approved:,}"
                out[f"merchant.{name}.pending"] = f"{d.pending:,}"
                out[f"merchant.{name}.disapproved"] = f"{d.disapproved:,}"
        if self.complete:
            out["merchant.mismatch_products"] = f"{self.mismatch_products:,}"
        pct = self.mismatch_pct
        if pct is not None:
            out["merchant.mismatch_pct"] = f"{pct}%"
        if self.performance is not None:
            out["merchant.impressions"] = f"{self.performance.impressions:,}"
            out["merchant.clicks"] = f"{self.performance.clicks:,}"
            ctr = self.performance.ctr_pct
            if ctr is not None:
                out["merchant.ctr"] = f"{ctr}%"
        return out

"""What the Business API told us for one period, as plain facts.

Every field that may be unknown is None, and `gaps` says in words what could not be read or is
not stored. Nothing here is computed from a guess: a rate is only worked out from two known
counts. `metrics()` is the flat `name -> shown value` table the recommendations quote as their
evidence, so a recommendation can only cite a number that is really in the snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from aos.domain.growth.figures import Figure, rupees
from aos.domain.growth.merchant import Merchant
from aos.domain.growth.web import Web

MIN_ORDERS = 30
"""Fewer counted orders than this is too thin to judge products, prices or channels."""
MIN_CHECKOUTS = 10
"""Fewer checkouts than this is too thin to call a conversion rate a finding."""


@dataclass(frozen=True, slots=True)
class ProductRow:
    slug: str
    title: str
    status: str
    in_stock_variants: int
    total_variants: int
    units_sold: int
    sales_ex_tax: Decimal | None
    margin_min: Decimal | None
    margin_max: Decimal | None
    image_count: int = 0
    category: str = ""
    sellable_min: int | None = None
    """On-sale variants whose supplier synced within 48 h; None when the API does not send it."""
    sellable_max: int | None = None
    """Same, within 7 days."""
    oldest_sync: str = ""

    @property
    def freshness_known(self) -> bool:
        return self.sellable_min is not None and self.sellable_max is not None

    @property
    def certainly_buyable(self) -> bool:
        return self.sellable_min is not None and self.sellable_min > 0

    @property
    def possibly_buyable(self) -> bool:
        return not self.certainly_buyable and self.sellable_max is not None and self.sellable_max > 0

    @property
    def unavailable(self) -> bool:
        return self.total_variants > 0 and self.in_stock_variants == 0


@dataclass(frozen=True, slots=True)
class StockRange:
    """The shop's /stock counts for published products, which obey the supplier freshness rule.

    The real count of buyable products lies between `sellable_min` (every supplier held to the
    48 hour window) and `sellable_max` (every supplier given the 7 day window).
    """

    published: int
    on_sale: int
    sellable_min: int
    sellable_max: int

    def unavailable_range(self) -> tuple[Decimal, Decimal] | None:
        """(lowest, highest) percent of published products that cannot be bought; None if no products."""
        if self.published <= 0:
            return None

        def share(sellable: int) -> Decimal:
            gone = max(self.published - sellable, 0)
            return (Decimal(gone) * 100 / Decimal(self.published)).quantize(Decimal("0.1"))

        return share(self.sellable_max), share(self.sellable_min)


@dataclass(frozen=True, slots=True)
class Margin:
    contribution: Figure
    contribution_pct: Decimal | None
    net_revenue: Figure
    product_cost: Figure
    gateway_fee: Figure
    shipping_cost: Figure
    missing: tuple[str, ...] = ()
    """What the shop does not store, in words, straight from the API."""


@dataclass(frozen=True, slots=True)
class Snapshot:
    period_from: str
    period_to: str
    generated_at: str
    available: bool = True
    reason: str = ""
    """Why `available` is false: not configured, key refused, unreachable."""
    revenue: Decimal | None = None
    aov: Decimal | None = None
    orders_counted: int | None = None
    orders_completed: int | None = None
    checkouts: int | None = None
    payment_started: int | None = None
    placed: int | None = None
    payment_started_pct: Decimal | None = None
    placed_pct: Decimal | None = None
    cancellations: int | None = None
    refunds: int | None = None
    failed_payment_attempts: int | None = None
    orders_payment_failed: int | None = None
    test_orders_excluded: int | None = None
    attributed_pct: Decimal | None = None
    by_kind: tuple[tuple[str, int, Decimal | None], ...] = ()
    new_customers: int | None = None
    returning_customers: int | None = None
    margin: Margin | None = None
    products: tuple[ProductRow, ...] = ()
    products_total: int | None = None
    stock: StockRange | None = None
    """The /stock counts (freshness rule applied); None when they could not be read."""
    web: Web | None = None
    """Google Analytics and Search Console, when they are connected and were read."""
    merchant: Merchant | None = None
    """Google Merchant Center (the Shopping feed), when connected and read (weekly report only)."""
    newest_order_at: str = ""
    newest_product_sync_at: str = ""
    warnings: tuple[str, ...] = ()
    gaps: list[str] = field(default_factory=list)

    @property
    def thin(self) -> bool:
        """Too few orders to draw conclusions about what sells or what a channel does."""
        return self.orders_counted is None or self.orders_counted < MIN_ORDERS

    @property
    def products_complete(self) -> bool:
        return self.products_total is not None and len(self.products) >= self.products_total

    def published(self) -> tuple[ProductRow, ...]:
        return tuple(p for p in self.products if p.status == "PUBLISHED")

    def unavailable_share(self) -> Decimal | None:
        """Share (percent) of published products with no variant in stock; None when unknown."""
        listed = self.published()
        if not listed or not self.products_complete:
            return None
        gone = sum(1 for p in listed if p.unavailable)
        return (Decimal(gone) * 100 / Decimal(len(listed))).quantize(Decimal("0.1"))

    def metrics(self) -> dict[str, str]:
        """name -> how the report shows it. Only known values appear."""
        out: dict[str, str] = {}

        def put(name: str, value: object | None, shown: str | None = None) -> None:
            if value is not None:
                out[name] = shown if shown is not None else str(value)

        put("revenue", self.revenue, rupees(self.revenue))
        put("aov", self.aov, rupees(self.aov))
        put("orders.counted", self.orders_counted)
        put("orders.completed", self.orders_completed)
        put("funnel.checkouts", self.checkouts)
        put("funnel.payment_started", self.payment_started)
        put("funnel.placed", self.placed)
        put("funnel.payment_started_pct", self.payment_started_pct, _pct(self.payment_started_pct))
        put("funnel.placed_pct", self.placed_pct, _pct(self.placed_pct))
        put("cancellations", self.cancellations)
        put("refunds", self.refunds)
        put("payment.failed_attempts", self.failed_payment_attempts)
        put("payment.orders_failed", self.orders_payment_failed)
        put("test_orders_excluded", self.test_orders_excluded)
        put("traffic.attributed_pct", self.attributed_pct, _pct(self.attributed_pct))
        put("customers.new", self.new_customers)
        put("customers.returning", self.returning_customers)
        put("products.total", self.products_total)
        share = self.unavailable_share()
        put("products.unavailable_pct", share, _pct(share))
        if self.stock is not None:
            put("stock.published", self.stock.published)
            put("stock.sellable_min", self.stock.sellable_min)
            put("stock.sellable_max", self.stock.sellable_max)
            span = self.stock.unavailable_range()
            if span is not None:
                low, high = span
                put("products.unbuyable_pct_min", low, _pct(low))
                put("products.unbuyable_pct_max", high, _pct(high))
                put("products.unbuyable_range", low, _range_text(low, high))
        if self.margin is not None:
            m = self.margin
            if m.contribution.known:
                put("margin.contribution", m.contribution.amount, m.contribution.text())
            put("margin.pct", m.contribution_pct, _pct(m.contribution_pct))
            out["margin.basis"] = m.contribution.basis.value
        if self.web is not None:
            out.update(self.web.metrics())
        if self.merchant is not None:
            out.update(self.merchant.metrics())
        return out


def _range_text(low: Decimal, high: Decimal) -> str:
    return f"{low:.1f}%" if low == high else f"between {low:.1f}% and {high:.1f}%"


def _pct(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.1f}%"

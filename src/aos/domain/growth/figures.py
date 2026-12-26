"""A number and how sure we are of it.

Every money figure the Business API sends carries a basis: `actual` (stored data), `estimated`
(a rule, e.g. the gateway fee) or `missing` (the shop does not store it). Kabir keeps that tag
on everything he reports, and never turns a missing figure into a number.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any


class Basis(StrEnum):
    ACTUAL = "actual"
    ESTIMATED = "estimated"
    MISSING = "missing"

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {Basis.ACTUAL: 0, Basis.ESTIMATED: 1, Basis.MISSING: 2}


def worst(*bases: Basis) -> Basis:
    """The least certain of several bases."""
    return max(bases, key=lambda b: b.rank, default=Basis.ACTUAL)


def money(value: Any) -> Decimal | None:
    """Rupees from the API's string ("1499.00") or number; None when absent or not a number."""
    if value is None or isinstance(value, bool):
        return None
    try:
        found = Decimal(str(value))
    except InvalidOperation:
        return None
    return found if found.is_finite() else None


def number(value: Any) -> int | None:
    """A whole count from the API; None when absent."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return None


def percent(value: Any) -> Decimal | None:
    return money(value)


def rupees(value: Decimal | None) -> str:
    """Rs 1,499.00, or 'not available' for None (never 0 for unknown)."""
    return "not available" if value is None else f"Rs {value:,.2f}"


@dataclass(frozen=True, slots=True)
class Figure:
    amount: Decimal | None
    basis: Basis

    @property
    def known(self) -> bool:
        return self.amount is not None and self.basis is not Basis.MISSING

    def text(self) -> str:
        if not self.known:
            return "not available (missing)"
        tag = "" if self.basis is Basis.ACTUAL else f" ({self.basis.value})"
        return f"{rupees(self.amount)}{tag}"


def figure(raw: Any) -> Figure:
    """A `{amount, basis}` object from the margin endpoint; anything odd reads as missing."""
    if not isinstance(raw, dict):
        return Figure(None, Basis.MISSING)
    try:
        basis = Basis(str(raw.get("basis", "missing")))
    except ValueError:
        basis = Basis.MISSING
    amount = money(raw.get("amount"))
    return Figure(amount, basis if amount is not None else Basis.MISSING)

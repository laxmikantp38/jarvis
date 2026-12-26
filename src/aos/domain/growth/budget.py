"""The growth budget: a small monthly ceiling, an append-only ledger, and a hard switch.

Paid advertising is OFF. `PAID_ADVERTISING_ENABLED` is a constant in code, not a setting: no
configuration, tool input, approval or prompt can turn it on. Changing it is a code change that
needs the owner's explicit say-so (the checkout and payment reliability work comes first).

Every other external spend is checked against the ceiling here, and still needs his Telegram
approval before it is recorded. The ledger only records what he approved; This code moves no money.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

PAID_ADVERTISING_ENABLED = False
"""The hard switch. Leave False until the owner says paid advertising may start."""

CEILING_RUPEES = Decimal("1000")
"""Per calendar month (India). Configuration may lower it, never raise it."""

_ADS_WORDS = re.compile(
    r"\b(ads?|advert\w*|boost\w*|sponsor\w*|promot\w*|campaign spend|cpc|ppc|meta ads|"
    r"google ads|facebook ads|instagram ads|influencer)\b",
    re.IGNORECASE,
)


class Category(StrEnum):
    PAID_ADS = "paid_ads"
    TOOLS = "tools"
    CONTENT = "content"
    OTHER = "other"


class Outcome(StrEnum):
    RECORDED = "recorded"
    """He approved it and it is in the ledger."""
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    at: datetime
    amount: Decimal
    purpose: str
    category: Category
    outcome: Outcome
    approval_id: str = ""
    recommendation_id: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at.isoformat(),
            "amount": str(self.amount),
            "purpose": self.purpose,
            "category": self.category.value,
            "outcome": self.outcome.value,
            "approval_id": self.approval_id,
            "recommendation_id": self.recommendation_id,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Entry:
        return cls(
            id=str(raw["id"]),
            at=datetime.fromisoformat(raw["at"]),
            amount=Decimal(str(raw["amount"])),
            purpose=str(raw.get("purpose", "")),
            category=Category(raw.get("category", "other")),
            outcome=Outcome(raw.get("outcome", "recorded")),
            approval_id=str(raw.get("approval_id", "")),
            recommendation_id=str(raw.get("recommendation_id", "")),
            note=str(raw.get("note", "")),
        )


def category_of(raw: str, purpose: str = "") -> Category:
    """The category asked for, but anything that reads like advertising is paid advertising."""
    try:
        asked = Category(raw.strip().lower()) if raw.strip() else Category.OTHER
    except ValueError:
        asked = Category.OTHER
    if asked is Category.PAID_ADS or _ADS_WORDS.search(purpose) or _ADS_WORDS.search(raw):
        return Category.PAID_ADS
    return asked


def month_key(moment: datetime, zone: ZoneInfo) -> str:
    return f"{moment.astimezone(zone):%Y-%m}"


@dataclass(frozen=True, slots=True)
class Budget:
    entries: tuple[Entry, ...]
    zone: ZoneInfo
    ceiling: Decimal = CEILING_RUPEES

    @property
    def cap(self) -> Decimal:
        return min(self.ceiling, CEILING_RUPEES)

    def spent(self, now: datetime) -> Decimal:
        month = month_key(now, self.zone)
        return sum(
            (
                e.amount
                for e in self.entries
                if e.outcome is Outcome.RECORDED and month_key(e.at, self.zone) == month
            ),
            Decimal(0),
        )

    def remaining(self, now: datetime) -> Decimal:
        return max(self.cap - self.spent(now), Decimal(0))

    def refusal(self, amount: Decimal, category: Category, now: datetime) -> str | None:
        """Why this spend may not even be asked about; None when it may go to approval."""
        if category is Category.PAID_ADS and not PAID_ADVERTISING_ENABLED:
            return (
                "paid advertising is switched off: no ad, boost or sponsored spend is "
                "possible until the owner turns it on in code"
            )
        if amount <= 0:
            return "the amount must be more than zero rupees"
        if amount > self.remaining(now):
            return (
                f"Rs {amount:,.2f} is over what is left of this month's Rs {self.cap:,.0f} "
                f"ceiling (Rs {self.remaining(now):,.2f} left)"
            )
        return None

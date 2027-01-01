"""Settings of the Chief Growth Officer, kept apart so settings.py stays under the size limit."""

from __future__ import annotations

from datetime import time
from typing import Literal

from pydantic import BaseModel, Field


class GrowthSettings(BaseModel):
    """The Chief Growth Officer: who he is, when his reports go out, where the data comes from.

    There is deliberately no setting for paid advertising: it is a constant in the budget code.
    """

    name: str = "Zara"
    enabled: bool = True
    daily_at: str = "08:30"
    weekly_day: str = "mon"
    source: Literal["api", "fixtures"] = "api"
    """api reads the store's Business API; fixtures reads fixtures_dir (a dry run, no network)."""
    api_base_url: str = "https://ghumr.in/api/bi/v1"
    key_name: str = "bi_api_key_ghumr"
    """The keychain entry (service aos) that holds the Business API key. Never the key itself."""
    fixtures_dir: str = ""
    ga4_property_id: str = ""
    """The numeric GA4 property id (GA4 Admin > Property settings). Empty = not connected."""
    search_console_site: str = ""
    """`sc-domain:ghumr.in` or `https://ghumr.in/`, exactly as in Search Console. Empty = not connected."""
    merchant_account_id: str = ""
    """The numeric Google Merchant Center account id (Merchant Center > Settings). Empty = not connected."""
    google_key_name: str = "google_reporting_sa"
    """The keychain entry (service aos) holding the read-only service-account JSON key."""
    monthly_ceiling: float = Field(default=1000.0, ge=0, le=1000.0)
    """Rupees per month; may be lowered here, never raised above Rs 1,000."""

    watch_shop: bool = True
    """Look at the shop every five minutes and tell the owner when it is down."""
    watch_also: list[str] = []
    """Other sites of the owner looked at the same way, by host name (`shop.example.com`)."""

    ideas_per_day: int = Field(default=3, ge=0, le=10)
    """The most growth ideas put to the owner in one day."""
    idea_memory_days: int = Field(default=30, ge=1, le=365)
    """A refused idea is not suggested again within this many days."""
    message_max_chars: int = Field(default=500, ge=120, le=1500)
    """The longest message or approval card Zara sends to Telegram; longer is cut cleanly."""
    max_messages_per_day: int = Field(default=5, ge=1, le=20)
    """The most messages Zara starts to the owner in one day (the run's summary included)."""

    @property
    def daily_time(self) -> time:
        return time.fromisoformat(self.daily_at)

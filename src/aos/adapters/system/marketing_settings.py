"""The marketing settings: the brands, the lead and the daily reel plan."""

from __future__ import annotations

from datetime import time
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class BrandSettings(BaseModel):
    key: str
    name: str
    site: str
    tagline: str = ""
    voice: str = ""
    audience: str = ""
    primary: str = "#851e20"
    secondary: str = "#0a4446"
    background: str = "#fffdf9"
    ink: str = "#1a1a1a"
    accent: str = ""
    """Optional festive detail colour (a poster's gold); empty derives one from the others."""
    logo: str = ""
    end_card: str = ""
    facebook_page_id: str = ""
    instagram_user_id: str = ""
    youtube: bool = False
    hashtags: list[str] = Field(default_factory=list)
    publish_mode: Literal["test", "live"] = "test"
    """test: the whole publishing flow runs against a test publisher and nothing is sent.
    live needs his separate OK, and is set here only - never from the UI."""


MIN_REELS = 3
MAX_REELS = 5


class MarketingSettings(BaseModel):
    """The two stores, and how much the team does without being asked."""

    autopilot: bool = True
    autopilot_at: str = "09:30"
    auto_publish: bool = False
    posts_per_day: int = Field(default=1, ge=0, le=10)
    video_days: list[str] = Field(default_factory=lambda: ["mon", "wed", "fri"])
    lead: Literal["growth", "manager"] = "growth"
    """Who runs the morning job: the Chief Growth Officer ("growth", plans with the team and makes
    the day's reels) or the Social Media & Content Manager ("manager": one image post)."""
    reels_per_day: int = 4
    """Reels the lead makes and sends for approval each day; kept between 3 and 5."""
    lead_steps: int = Field(default=120, ge=30, le=300)
    """The step budget of the lead's daily and catch-up jobs (others get `model.max_steps`)."""
    plan_approval: bool = True
    """The lead puts the day's plan to the owner on Telegram first; nothing is produced before
    he approves it. False goes straight to production (every post still needs its own approval)."""
    plan_max_per_day: int = Field(default=4, ge=1, le=10)
    """Plans the owner may be asked for in a day; a refused plan is replaced by a different one."""
    plan_gap_minutes: int = Field(default=20, ge=0, le=240)
    """The least time between two plan proposals."""
    plan_remind_at: str = "11:30"
    """If the plan is still unanswered after this time the catch-up check reminds him once."""
    catchup_every_minutes: int = Field(default=75, ge=15, le=240)
    """How often, between the morning run and `catchup_until`, the day's reel count is checked."""
    catchup_until: str = "22:00"
    catchup_max: int = Field(default=3, ge=0, le=6)
    """The most "finish today's reels" jobs in one day; 0 turns the catch-up off."""
    brands: list[BrandSettings] = Field(default_factory=list)

    @field_validator("reels_per_day", mode="after")
    @classmethod
    def _reels_in_range(cls, value: int) -> int:
        return max(MIN_REELS, min(MAX_REELS, value))

    @property
    def plan_remind_time(self) -> time:
        return time.fromisoformat(self.plan_remind_at)

    @property
    def catchup_end(self) -> time:
        return time.fromisoformat(self.catchup_until)

    @property
    def autopilot_time(self) -> time:
        return time.fromisoformat(self.autopilot_at)

    def brand(self, key: str) -> BrandSettings | None:
        wanted = key.strip().lower()
        return next((b for b in self.brands if b.key == wanted or b.name.lower() == wanted), None)

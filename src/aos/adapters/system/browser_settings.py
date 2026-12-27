"""`[browser]`: the assistant's own browser window."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class BrowserSettings(BaseModel):
    enabled: bool = True
    channel: Literal["auto", "chrome", "msedge", "chromium"] = "auto"
    """auto: installed Chrome, else Edge, else Playwright's own Chromium."""
    idle_close_minutes: float = Field(default=10.0, ge=1, le=240)
    """The window closes after this long unused, unless something is playing."""
    search_engine: Literal["duckduckgo", "google", "bing"] = "duckduckgo"
    media_site: Literal["youtube"] = "youtube"

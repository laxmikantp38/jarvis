"""`[computer]`: quick computer commands by voice, chat and Telegram."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ComputerSettings(BaseModel):
    enabled: bool = True
    """Off keeps it off whatever the Desktop Control page's switch says."""
    talk_volume: int = Field(default=20, ge=0, le=100)
    """The player's volume while a talk is open; put back afterwards."""

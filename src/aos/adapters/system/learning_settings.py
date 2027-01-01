"""Settings of the team learning in free time, kept apart so settings.py stays small."""

from __future__ import annotations

from datetime import time

from pydantic import BaseModel, Field


class LearningSettings(BaseModel):
    """When the team studies in free time, one member after the other. Each study is one team job."""

    enabled: bool = True
    from_time: str = "10:00"
    until_time: str = "21:00"
    per_day: int = Field(default=7, ge=0, le=14)
    """Studies in a day, seven being one each; each may bring at most one idea to the owner."""
    night_per_day: int = Field(default=4, ge=0, le=6)
    """Quiet studies between 00:30 and 06:00: they fill the memory and message nobody."""
    gap_minutes: int = Field(default=75, ge=30, le=720)
    free_minutes: int = Field(default=10, ge=1, le=240)
    """The team must have had nothing to do for this long."""

    @property
    def window(self) -> tuple[time, time]:
        return time.fromisoformat(self.from_time), time.fromisoformat(self.until_time)

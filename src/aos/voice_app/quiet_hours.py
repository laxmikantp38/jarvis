"""`[voice_app] quiet_hours`: the wake word still works, nothing is said unasked, softer."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from aos.common.timeutil import utc_now
from aos.domain.notification.policy import TimeWindow

NIGHT_VOLUME = 0.45


def is_quiet(window: str, zone: str, now: datetime | None = None) -> bool:
    if not window:
        return False
    try:
        local = (now or utc_now()).astimezone(ZoneInfo(zone))
        return TimeWindow.parse(window).contains(local.time())
    except (ValueError, KeyError):
        return False

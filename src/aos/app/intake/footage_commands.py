"""`footage`: report the reserve, set it (`footage 5`) or add to it (`footage +3`)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from aos.domain.content.footage import FootageReserve, assess
from aos.ports.persistence.content import FootageRepository


def footage_reply(
    footage: FootageRepository, text: str, now: datetime, zone: ZoneInfo, horizon_days: int
) -> str:
    argument = text.removeprefix("footage").strip()
    reserve = footage.get()

    if argument:
        try:
            reserve = _applied(reserve, argument)
        except ValueError:
            return "Tell me a number: 'footage 5' to set it, or 'footage +3' to add."
        footage.save(reserve)

    shortfall = assess(reserve, now.astimezone(zone).date(), horizon_days)
    if shortfall is None:
        return f"{reserve.days_covered} days of footage. Nothing to worry about."
    return shortfall.describe()


def _applied(reserve: FootageReserve, argument: str) -> FootageReserve:
    if argument.startswith("+"):
        return reserve.add(int(argument[1:]))
    if argument.startswith("-"):
        return reserve.spend(int(argument[1:]))
    return FootageReserve(
        clips_available=int(argument),
        clips_per_publish=reserve.clips_per_publish,
    )

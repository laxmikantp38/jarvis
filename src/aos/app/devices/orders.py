"""While a standby computer carries out an order from the main one.

Standby holds back what this computer would do by itself. It does not hold back what the main
computer asked for, one command at a time. This opens that one hold and no other: the switches,
the emergency stop, the folder limits and the hold on publishing stay as they are.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from aos.app.system.role import Role, RoleKeeper

_ordered: ContextVar[bool] = ContextVar("ordered_by_main_computer", default=False)


@contextmanager
def under_orders() -> Iterator[None]:
    token = _ordered.set(True)
    try:
        yield
    finally:
        _ordered.reset(token)


def standby_hold(role: RoleKeeper) -> str | None:
    """Why a quick command may not act here because of the role; None when it may."""
    if _ordered.get() and role.role is Role.STANDBY:
        return None
    return role.refusal()

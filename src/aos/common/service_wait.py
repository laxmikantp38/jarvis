"""A model call that is waiting on someone else's service: a provider retry or a cooling model.

The adapter or the ladder says so here; whoever runs the job (the team) listens through a
context variable, so nothing below the team needs to know about jobs. With no listener set
both calls do nothing. A listener must never raise into the model call.
"""

from __future__ import annotations

import contextvars
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager

log = logging.getLogger(__name__)

Listener = Callable[[str, bool], None]
"""(what it waits on, True when the wait starts and False when it ends)."""

_listener: contextvars.ContextVar[Listener | None] = contextvars.ContextVar(
    "service_wait", default=None
)


def _tell(detail: str, *, waiting: bool) -> None:
    listener = _listener.get()
    if listener is None:
        return
    try:
        listener(detail, waiting)
    except Exception:  # the model call goes on whatever the listener does
        log.warning("service wait listener failed", exc_info=True)


def waiting(detail: str) -> None:
    """The call is about to wait on an outside service."""
    _tell(detail, waiting=True)


def resumed() -> None:
    """The wait is over; the call carries on."""
    _tell("", waiting=False)


@contextmanager
def waits_on(detail: str) -> Iterator[None]:
    waiting(detail)
    try:
        yield
    finally:
        resumed()


@contextmanager
def listening(listener: Listener) -> Iterator[None]:
    """Hear every wait inside this block, including on threads that copy the context."""
    token = _listener.set(listener)
    try:
        yield
    finally:
        _listener.reset(token)

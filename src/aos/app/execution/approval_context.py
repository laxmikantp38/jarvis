"""The approval a tool is running under, for tools that must record it (a publish does).

The executor sets it around the one call an approval was spent on; everywhere else it is
None. Read-only for tools: it says who said yes, it never grants anything.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from aos.domain.execution.approval import Request

_running: ContextVar[Request | None] = ContextVar("running_approval", default=None)


@contextmanager
def running_under(approval: Request | None) -> Iterator[None]:
    token = _running.set(approval)
    try:
        yield
    finally:
        _running.reset(token)


def running_approval() -> Request | None:
    return _running.get()

"""The approval a tool is running under, for tools that must record it (a publish does).

The executor sets it around the one call an approval was spent on; everywhere else it is
None. Read-only for tools: it says who said yes, it never grants anything.

Also here: whether the job making a call has already read something he does not control. After
that, a long address or search may be carrying what was read, so it waits for his yes.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar

from aos.app.execution.browser_guard import long_address
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Request
from aos.domain.execution.registry import Registry, UnregisteredTool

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


_read_outside: ContextVar[bool] = ContextVar("read_outside", default=False)


@contextmanager
def after(actions: Iterable[Action], registry: Registry) -> Iterator[None]:
    """Around one call of a job that has already done `actions`."""
    token = _read_outside.set(any(_reads_outside(a, registry) for a in actions))
    try:
        yield
    finally:
        _read_outside.reset(token)


def _reads_outside(action: Action, registry: Registry) -> bool:
    if action.result is Result.REFUSED:
        return False
    try:
        return registry.get(action.tool).reads_untrusted_content
    except UnregisteredTool:
        return False


def may_carry_data(inputs: Mapping[str, str]) -> bool:
    """`raises` for the tools that ask the internet for an address."""
    return _read_outside.get() and long_address(inputs)

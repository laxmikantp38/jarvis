"""Ports for doing work.

A tool is deliberately a narrow thing: a name, and a call that takes strings
and returns strings with a stated outcome. Anything richer would tempt the
executor into knowing what a particular tool does, and the executor's value is
that it treats them all identically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from aos.domain.execution.action import Action
from aos.domain.execution.approval import Request


@dataclass(frozen=True, slots=True)
class ToolResult:
    ok: bool
    outputs: dict[str, str] = field(default_factory=dict)
    landed: tuple[str, ...] = ()
    not_landed: tuple[str, ...] = ()
    error: str = ""
    stage: str = ""
    contained: tuple[str, ...] = ()
    """Instruction-shaped passages found in the output. Not a failure."""

    @property
    def is_partial(self) -> bool:
        return bool(self.landed) and bool(self.not_landed)


class Tool(Protocol):
    """Implementations live in adapters; the domain never imports one."""

    @property
    def name(self) -> str: ...

    def invoke(self, inputs: dict[str, str]) -> ToolResult: ...


class ApprovalRepository(Protocol):
    def save(self, request: Request) -> None: ...

    def get(self, request_id: str) -> Request | None: ...

    def pending(self) -> list[Request]: ...

    def by_fingerprint(self, fingerprint: str) -> list[Request]: ...

    def recent(self, limit: int) -> list[Request]:
        """The newest requests of any outcome, newest first."""
        ...


class ActionLog(Protocol):
    """Append-only, like the event store. No update, no delete."""

    def append(self, action: Action) -> None: ...

    def recent(self, limit: int = 50) -> list[Action]: ...

    def completed_fingerprints(self) -> set[str]:
        """Used to refuse a repeat of work that already took effect (FR-45)."""
        ...

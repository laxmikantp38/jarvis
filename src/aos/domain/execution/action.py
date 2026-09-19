"""The record of something the agent actually did.

Written whether it worked or not. A failure that leaves no trace is how a
system comes to be trusted for work it never completed, so the outcome here
has no "assumed fine" state: it succeeded, it partly succeeded and says which
half, or it failed and says where.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from aos.domain.execution.approval import Channel
from aos.domain.execution.permission import Level


class Result(StrEnum):
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    """Something landed and something did not. Both must be named."""
    FAILED = "failed"
    REFUSED = "refused"
    """Never started: no permission, unregistered, or disabled."""


@dataclass(frozen=True, slots=True)
class Action:
    id: str
    tool: str
    level: Level
    inputs: dict[str, str]
    started_at: datetime
    finished_at: datetime
    result: Result
    fingerprint: str
    approved_by: Channel | None = None
    approval_id: str | None = None
    outputs: dict[str, str] = field(default_factory=dict)
    landed: tuple[str, ...] = ()
    """For a partial result: what did take effect. Empty is a claim too."""

    not_landed: tuple[str, ...] = ()
    error: str = ""
    stage: str = ""
    """Where it stopped, so the answer is not just "it broke"."""

    contained: tuple[str, ...] = ()
    """Content that tried to give instructions (AD-13).

    Kept apart from `not_landed` on purpose. A file full of prompt injection
    was still read successfully - the read did not partly fail, and calling it
    partial would make "partial" mean nothing.
    """

    def __post_init__(self) -> None:
        if self.result is Result.PARTIAL and not (self.landed or self.not_landed):
            msg = "a partial result that names nothing is indistinguishable from a lie"
            raise ValueError(msg)
        if self.result in {Result.FAILED, Result.REFUSED} and not self.error:
            msg = "a failure must say what failed"
            raise ValueError(msg)

    @property
    def duration_ms(self) -> int:
        return int((self.finished_at - self.started_at).total_seconds() * 1000)

    @property
    def succeeded(self) -> bool:
        """Deliberately narrow. Partial is not success."""
        return self.result is Result.SUCCEEDED

    @property
    def carried_an_injection_attempt(self) -> bool:
        return bool(self.contained)

    def describe(self) -> str:
        if self.result is Result.SUCCEEDED:
            note = (
                f" - content tried to give instructions, treated as data "
                f"({len(self.contained)} passage(s))"
                if self.contained
                else ""
            )
            return f"{self.tool}: done ({self.duration_ms} ms){note}"
        if self.result is Result.PARTIAL:
            return (
                f"{self.tool}: partly done. "
                f"Landed: {', '.join(self.landed) or 'nothing'}. "
                f"Did not: {', '.join(self.not_landed) or 'nothing'}."
            )
        where = f" at {self.stage}" if self.stage else ""
        return f"{self.tool}: {self.result.value}{where} - {self.error}"

    def why(self) -> str:
        """Answers "why did it do this?" from the record alone (FR-91)."""
        if self.approved_by is None:
            return f"{self.tool} is L{self.level.value}, which needs no approval."
        return (
            f"{self.tool} is L{self.level.value}. Approved from "
            f"{self.approved_by.value} under {self.approval_id}."
        )

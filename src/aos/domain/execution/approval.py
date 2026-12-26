"""Asking, and the narrow window in which the answer counts.

An approval authorises one action and expires. It is not a setting, not a
session, and not a standing rule. The expiry exists because an approval that
sits open is an approval whose context has changed - "yes, push that" means
something different twenty minutes and three commits later.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from aos.domain.execution.permission import Level, expiry_for

HOURS_SHOWN = 120
"""A window this many minutes or longer is said in hours."""


class Outcome(StrEnum):
    PENDING = "pending"
    GRANTED = "granted"
    REFUSED = "refused"
    EXPIRED = "expired"
    USED = "used"
    """Spent. An approval is good for exactly one action (FR-39)."""


class Channel(StrEnum):
    LOCAL_UI = "local-ui"
    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"
    CLI = "cli"

    @property
    def is_local(self) -> bool:
        """Only the machine itself. A chat session is not the machine."""
        return self in {Channel.LOCAL_UI, Channel.CLI}


class ApprovalError(PermissionError):
    """Refused for a stated reason. The reason is the useful part."""


@dataclass(frozen=True, slots=True)
class Request:
    """What is being asked, in the words the approver will see."""

    id: str
    tool: str
    level: Level
    action: str
    """Exactly what will happen, in one line."""

    target: str
    """What it happens to. A repo, a file, a person."""

    consequences: str
    """What cannot be undone. Empty only when genuinely nothing."""

    requested_at: datetime
    fingerprint: str
    """Identifies the concrete action, so the same one is never run twice."""

    outcome: Outcome = Outcome.PENDING
    decided_at: datetime | None = None
    decided_by: Channel | None = None
    chosen: tuple[tuple[str, str], ...] = ()
    """Inputs he fixed when he said yes (a post's platforms, its time); they win at run time."""

    @property
    def expires_at(self) -> datetime:
        return self.requested_at + expiry_for(self.tool, self.level)

    def has_expired(self, now: datetime) -> bool:
        return now >= self.expires_at

    def status(self, now: datetime) -> Outcome:
        """Expiry is a fact about the clock, not an event someone must fire."""
        if self.outcome is Outcome.PENDING and self.has_expired(now):
            return Outcome.EXPIRED
        return self.outcome

    def prompt(self) -> str:
        lines = [
            f"Approve? {self.action}  (id {self.id})",
            f"  target: {self.target}",
            f"  this is L{self.level.value} - {self.level.describe()}",
        ]
        if self.consequences:
            lines.append(f"  cannot be undone: {self.consequences}")
        minutes = int(expiry_for(self.tool, self.level).total_seconds() // 60)
        left = f"{minutes // 60} hours" if minutes >= HOURS_SHOWN else f"{minutes} minutes"
        lines.append(f"  expires in {left}")
        return "\n".join(lines)

    def grant(
        self, now: datetime, via: Channel, chosen: tuple[tuple[str, str], ...] = ()
    ) -> Request:
        self._check_open(now)
        if self.level.local_ui_only and not via.is_local:
            msg = (
                f"L{self.level.value} cannot be approved from {via.value}. "
                "Use the local interface - a compromised chat session must not "
                "be able to authorise this."
            )
            raise ApprovalError(msg)
        return replace(self, outcome=Outcome.GRANTED, decided_at=now, decided_by=via, chosen=chosen)

    def refuse(self, now: datetime, via: Channel) -> Request:
        self._check_open(now)
        return replace(self, outcome=Outcome.REFUSED, decided_at=now, decided_by=via)

    def spend(self, now: datetime) -> Request:
        """Called the moment before the action runs, so it cannot be replayed."""
        if self.status(now) is not Outcome.GRANTED:
            msg = f"{self.id} is {self.status(now).value}, not granted"
            raise ApprovalError(msg)
        return replace(self, outcome=Outcome.USED)

    def _check_open(self, now: datetime) -> None:
        current = self.status(now)
        if current is Outcome.EXPIRED:
            msg = f"{self.id} expired at {self.expires_at:%H:%M}. Ask again if it still applies."
            raise ApprovalError(msg)
        if current is not Outcome.PENDING:
            msg = f"{self.id} was already {current.value}"
            raise ApprovalError(msg)

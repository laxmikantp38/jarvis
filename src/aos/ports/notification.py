"""What the scheduler produces. It never delivers anything itself (AD-11).

Swapping Telegram for a phone call, or lifting the notifier to a server later,
touches an adapter and nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from aos.domain.scheduling.trigger import Delivery, NotificationClass


@dataclass(frozen=True, slots=True)
class NotificationRequest:
    dedupe_key: str
    """Deterministic: (trigger identity, target occurrence). Two producers raising
    the same real-world event collapse to one delivery (AD-23)."""

    title: str
    body: str
    notification_class: NotificationClass
    due_at: datetime
    late: bool = False
    """Raised after the fact, because the machine was off when it came due."""

    voice: bool = False
    """Also speak it, where the channel can (the alarm's telegram-voice channel)."""

    project_key: str = ""
    """Which venture this concerns, so a mode can hold it back (FR-61).

    Empty means it belongs to no venture and is never suppressed on that
    basis - a wake-up call is not Railzy business.
    """

    alarm: bool = False
    """An alarm or its escalation: it still goes out in a pause that lets alarms ring."""

    deliver: Delivery = Delivery.TEXT
    """Typed, a voice note or a call; a call the notifier cannot make becomes a voice note."""

    speaker: str = ""
    """The member key whose voice says it; empty for the chief."""

    approvals: tuple[str, ...] = ()
    """Approval ids it is about: each gets Approve / Decline buttons where the channel can."""


class Notifier(Protocol):
    def submit(self, request: NotificationRequest) -> None:
        """Accept a request. Classification, budget, quiet hours and channel
        selection are the notifier's business, not the caller's."""
        ...


def dedupe_key(trigger_key: str, due_at: datetime) -> str:
    return f"{trigger_key}@{due_at.isoformat()}"

"""A channel carries messages both ways (AD-6).

Send-only would have to be rebuilt the moment a reply needs to do something,
so receive is part of the contract from the start. Inbound messages from every
channel converge on one intake path; no channel gets a private route into the
system.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from aos.domain.scheduling.trigger import NotificationClass

ACCOUNT_CHANNEL = "telegram-account"
"""The assistant's own Telegram user account, messaging the owner (no buttons: replies by id)."""


@dataclass(frozen=True, slots=True)
class OutboundMessage:
    dedupe_key: str
    title: str
    body: str
    notification_class: NotificationClass
    late: bool = False
    workspace: str = ""
    """The display name of the workspace this is about; empty when it is about none."""
    urgent: bool = False
    """An approval or a reply to the owner: it never waits behind a rate limit."""
    voice: bool = False
    """Also deliver it spoken, where the channel can; the text always goes first."""
    approvals: tuple[str, ...] = ()
    """Approval ids this message asks about: the only thing that earns it answer buttons."""
    feedback: str = ""
    """The job whose final reply this is: it earns good and poor buttons, where the channel can."""
    speaker: str = ""
    """The member key whose voice says it when it goes as a voice note; empty for the chief."""

    def rendered(self) -> str:
        prefix = "(missed while I was off) " if self.late else ""
        same = self.title.strip().casefold() == self.body.strip().casefold()
        words = self.title if same else f"{self.title}\n{self.body}"  # never the same line twice
        return with_workspace(self.workspace, f"{prefix}{words}".strip())


def with_workspace(name: str, text: str) -> str:
    """`GHUMR: ` in front of a message about a workspace, once and never twice."""
    if not name or text.startswith(f"{name}:"):
        return text
    return f"{name}: {text}"


SLASH_COMMANDS: tuple[tuple[str, str], ...] = (
    ("help", "What I understand"),
    ("status", "Is everything running"),
    ("projects", "Every project and workspace"),
    ("team", "Who is working on what"),
    ("tasks", "What is open"),
    ("approvals", "What waits on your OK"),
    ("reports", "The weekly review"),
    ("videos", "Recent videos"),
    ("alarms", "What is scheduled next"),
    ("ghumr", "GHUMR summary"),
    ("bazaar", "GHUMR Bazaar summary"),
    ("railzy", "Railzy summary"),
    ("etu", "Explore The Unmapped summary"),
    ("meeting", "Call the team to the meeting room"),
    ("model", "Switch an employee's model for a while"),
    ("pause", "Pause everything: schedule, marketing run and jobs"),
    ("resume", "Resume after a pause"),
    ("stop", "Emergency stop: pause and cancel every open job"),
)
"""The command menu Telegram shows; the router answers each of them."""


@dataclass(frozen=True, slots=True)
class InboundMessage:
    channel: str
    external_id: str
    """The channel's own message id, used to discard duplicates on reconnect."""

    sender: str
    text: str
    received_at: datetime
    voice: bool = False
    """The words were spoken (a voice note or the microphone), not typed."""
    member: str = ""
    """Whose thread the owner has open when this is free text; empty for the chief."""
    reply_to_text: str = ""
    """The text of the message this one answers, where the channel says; empty otherwise."""
    secondhand: bool = False
    """Forwarded, or from a group: not his own words here, so never a command or a decision."""


@dataclass(frozen=True, slots=True)
class DeliveryResult:
    channel: str
    delivered: bool
    detail: str | None = None


MessageHandler = Callable[[InboundMessage], None]


class Channel(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def reaches_a_real_person(self) -> bool:
        """False for stubs. A development run must never message anyone."""
        ...

    def send(self, message: OutboundMessage) -> DeliveryResult: ...

    def start(self, on_message: MessageHandler) -> None:
        """Begin receiving. Outbound-only connection: no inbound port (AD-5)."""
        ...

    def stop(self) -> None: ...

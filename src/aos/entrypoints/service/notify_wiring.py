"""Where the team's messages go: back to where he asked, and approvals to wherever reaches him."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from aos.domain.notification.plain_words import for_phone
from aos.domain.scheduling.trigger import NotificationClass
from aos.ports.channel import ACCOUNT_CHANNEL, Channel, OutboundMessage

CardFor = Callable[[str], Any]
"""approval id -> a post's card (text, media, rows), or None for any other approval."""
CARD_MAKERS: list[CardFor] = []
"""Set once by the post wiring; every TeamNotify sends a post approval as its card."""
CARD_SENT: list[Callable[[str], None]] = []
"""Told the approval id of each card that went out (the post is then queued)."""


class TeamNotify:
    """Work asked for in the local interface is shown there, so it is not echoed to his phone.

    An approval goes to the phone whatever its origin, because the point is that he can answer
    it from anywhere. Only an approval message carries ids, and so only it gets buttons (or, from
    the assistant's own account, the "reply yes <id>" lines). With `[telegram] sender = "account"`
    an approval goes from the account first; everything else keeps to the channel it came from,
    or the bot. A channel that does not deliver hands the message to the next one.
    """

    def __init__(self, channels: list[Channel]) -> None:
        self._channels = channels

    def __call__(self, origin: str, text: str, files: tuple[str, ...]) -> None:
        if origin == "local-ui":
            return
        self._send(origin, text, files, (), urgent=origin == "approval")

    def approval(self, text: str, ids: tuple[str, ...], files: tuple[str, ...]) -> None:
        """A post's approval goes as its card (media, every word, real buttons) where a channel
        can show one; anything else, or a card nobody could show, as the plain approval."""
        plain = tuple(i for i in ids if not self._card(i))
        if plain or not ids:
            self._send("approval", text, files, plain, urgent=True)

    def _card(self, approval_id: str) -> bool:
        card = next((c for make in CARD_MAKERS if (c := make(approval_id)) is not None), None)
        if card is None:
            return False
        for channel in self._targets("approval"):
            sender = getattr(channel, "send_card", None)
            if sender is None:
                continue
            result = sender(card.text, card.media, card.rows)
            if result is None or result.delivered:
                for sent in CARD_SENT:
                    sent(approval_id)
                return True
        return False

    def reply(self, origin: str, text: str, files: tuple[str, ...], job_id: str) -> None:
        """A top-level job's final reply: like any result, plus good / poor buttons for the job."""
        if origin == "local-ui":
            return
        self._send(origin, text, files, (), urgent=origin == "approval", feedback=job_id)

    def _send(  # noqa: PLR0913 - one message's facts
        self,
        origin: str,
        text: str,
        files: tuple[str, ...],
        ids: tuple[str, ...],
        *,
        urgent: bool,
        feedback: str = "",
    ) -> None:
        message = OutboundMessage(
            dedupe_key=f"team:{uuid4().hex}",
            title="",
            body=text if ids or origin == "approval" else for_phone(text),  # an OK: every word
            notification_class=NotificationClass.NORMAL,
            urgent=urgent,
            approvals=ids,
            feedback=feedback,
        )
        for channel in self._targets(origin):
            result = channel.send(message)
            if result is not None and not result.delivered:
                continue  # the next one takes it
            sender = getattr(channel, "send_file", None)
            for file in files[:4]:
                if sender is not None:
                    sender(Path(file), "")
            return

    def _targets(self, origin: str) -> list[Channel]:
        """Where to try, in order: the channel he used, else the phone, the console last."""
        account = [c for c in self._channels if c.name == ACCOUNT_CHANNEL]
        others = [c for c in self._channels if c.name != ACCOUNT_CHANNEL]
        real = [c for c in others if c.reaches_a_real_person]
        named = [c for c in self._channels if c.name == origin]
        if origin == "approval":  # the bot first: only it can show Approve / Decline buttons
            return [*real, *account, *others[-1:]]
        return named or [*real[:1], *account, *others[-1:]][:1]

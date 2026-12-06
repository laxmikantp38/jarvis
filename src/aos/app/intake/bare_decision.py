"""A bare "yes" or "no": it answers the approval he was just shown, and nothing else.

A bare answer acts only when exactly one request is open AND that request is the approval card
most recently put in front of him in this conversation, with nothing said after it. Anything else
(a card that expired, a new request he has not seen, a question asked since, a request that never
had a card) gets "Which one?" with a card for every open request, so he decides what he can see.

From the assistant's own Telegram account there are no cards and no buttons, so a bare answer
there never acts: it gets "Which one? Reply yes <id>" and the open requests with their ids.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from aos.app.team.conversation import Conversation
from aos.domain.execution.approval import Outcome
from aos.domain.execution.brief import brief_of, card_payload
from aos.domain.execution.permission import Level
from aos.domain.team.conversation import ASSISTANT
from aos.ports.channel import ACCOUNT_CHANNEL

NOTHING = "Nothing is waiting for your approval right now."
LOOKBACK = 40


def open_requests(execution: Any, now: datetime) -> list[Any]:
    pending = execution.executor.approvals.pending()
    return [r for r in pending if r.status(now) is Outcome.PENDING]


def _compatible(card_channel: str, channel: str) -> bool:
    """Spoken messages are stored as `voice`, whichever screen or phone they came through."""
    return "voice" in {card_channel, channel} or card_channel == channel


def last_seen(conversation: Conversation | None, channel: str) -> str:
    """The approval id of the newest card in the thread, when nothing was said after it."""
    if conversation is None:
        return ""
    for message in reversed(conversation.repo.active("chief", LOOKBACK)):
        if message.speaker != ASSISTANT:
            continue
        if message.kind != "approval" or not message.payload:
            return ""  # the assistant said something else since: the card is no longer "this"
        if not _compatible(message.channel, channel):
            return ""
        return str(message.payload.get("approval_id", ""))
    return ""


def resolve(
    execution: Any,
    conversation: Conversation | None,
    now: datetime,
    channel: str,
    *,
    granted: bool = True,
) -> tuple[str, str]:
    """(reply, approval id). The id is empty when the reply is the whole answer."""
    found = open_requests(execution, now)
    if not found:
        return NOTHING, ""
    lines = [f"{brief_of(r).summary} (id {r.id})" for r in found[:4]]
    if channel == ACCOUNT_CHANNEL:
        verb = "yes" if granted else "no"
        return f"Which one? Reply {verb} <id>.\n" + "\n".join(lines), ""
    if len(found) == 1 and last_seen(conversation, channel) == found[0].id:
        only = found[0]
        if granted and only.level >= Level.HIGH_RISK:
            return "That one can't be undone, so please use its Approve button.", ""
        return "", only.id
    if conversation is not None:
        conversation.which_one("chief", [card_payload(r) for r in found], channel)
    return "Which one?\n" + "\n".join(lines), ""

"""Rating a reply from a chat channel: the good / poor buttons, `/poor <why>` and `/correct <rule>`.

A poor tap asks what was wrong; the next single line within three minutes is the reason,
and "skip" leaves it at the mark. A line that reads as a new request is not the reason: it
goes on as a request. `/poor` and `/correct` are sent as a reply to one of the team's
messages, which names the reply being rated.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from aos.app.feedback.service import FeedbackService
from aos.app.intake import slash
from aos.domain.team.complexity import Level, level_of
from aos.domain.team.feedback import MAX_REASON, POOR, FeedbackError
from aos.ports.channel import InboundMessage

WAIT = timedelta(minutes=3)
ASK = "What was wrong? (one line, or skip)"
UNKNOWN = (
    "I can't tell which reply that was. Reply to one of the team's answers with "
    "/poor and what was wrong."
)
SKIPS = {"skip", "no", "nothing", "none", "-"}
COMMANDS = {"rate", "poor", "correct"}
CRITIQUE = (
    "don't",
    "dont",
    "do not",
    "never",
    "too ",
    "not ",
    "no ",
    "wrong",
    "should",
    "galat",
    "mat ",
)
"""How a line saying what was wrong usually starts; such a line is the reason, not a request."""


@dataclass
class FeedbackCommands:
    service: FeedbackService
    now: Callable[[], datetime]
    waiting: dict[str, tuple[datetime, int]] = field(default_factory=dict)
    """channel -> (when, rating id) whose reason the next line may be."""

    def take(self, message: InboundMessage) -> str | None:
        """The answer when this message is about feedback; None leaves it to the intake."""
        command = slash.parse(message.text)
        if command is not None:
            name, rest = command
            if name not in COMMANDS:
                self.waiting.pop(message.channel, None)  # any other command ends the wait
                return None
            try:
                if name == "rate":
                    return self._rate(rest, message.channel)
                return self._quoted(rest, message, correction=name == "correct")
            except FeedbackError as refused:
                return f"I could not store that: {refused}."
        return self._reason(message)

    def _rate(self, rest: str, channel: str) -> str:
        """`/rate good <job>` or `/rate poor <job>`: what the buttons under a reply send."""
        rating, _, job_id = rest.strip().partition(" ")
        if not job_id.strip():
            return "Say which: '/rate good <job>' or '/rate poor <job>'."
        recorded = self.service.record(rating, job_id=job_id.strip())
        if recorded.feedback.rating != POOR:
            self.waiting.pop(channel, None)
            return recorded.note
        self.waiting[channel] = (self.now(), recorded.feedback.id)
        return ASK

    def _quoted(self, reason: str, message: InboundMessage, *, correction: bool) -> str:
        found = self.service.find_reply(message.reply_to_text)
        if found is None:
            return UNKNOWN
        message_id, job_id = found
        recorded = self.service.record(
            POOR, reason, message_id=message_id, job_id=job_id, correction=correction
        )
        if not reason.strip():
            self.waiting[message.channel] = (self.now(), recorded.feedback.id)
            return ASK
        self.waiting.pop(message.channel, None)
        return recorded.note

    def _reason(self, message: InboundMessage) -> str | None:
        waiting = self.waiting.pop(message.channel, None)
        if waiting is None or self.now() - waiting[0] > WAIT:
            return None
        text = message.text.strip()
        if not text or "\n" in text or len(text) > MAX_REASON:
            return None  # not a one-line answer: an ordinary message
        if level_of(text) >= Level.ANALYTICAL and not text.lower().startswith(CRITIQUE):
            return None  # a new request, not the reason: the mark stays without one
        if text.lower().rstrip(".!") in SKIPS:
            return "OK, noted without a reason."
        try:
            return self.service.add_reason(waiting[1], text).note
        except FeedbackError as refused:
            return f"I could not store that: {refused}."

"""A real phone call to the owner, from the assistant's own Telegram account.

The target is fixed when the caller is built (the configured `call_target`), so nothing that
holds a caller can ring anyone else. One call plays the given audio, pauses and plays it once
more, then hangs up; a live call instead bridges the call's audio to a voice conversation.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol, runtime_checkable

from aos.ports.audio import AudioPort


class CallOutcome(StrEnum):
    ANSWERED = "answered"
    MISSED = "missed"
    """Nobody picked up within the ring time."""
    DECLINED = "declined"
    FAILED = "failed"
    """The call could not be placed or broke off; `reason` says why."""


@dataclass(frozen=True, slots=True)
class CallResult:
    outcome: CallOutcome
    reason: str = ""


class Caller(Protocol):
    def call(self, audio: Path, *, ring_seconds: int) -> CallResult:
        """Ring the target; when answered play `audio`, pause 2 s, play it again, hang up.

        Blocks for the whole call. Never raises: a failure is a FAILED result with a reason.
        """
        ...


class LiveTalk(Protocol):
    """One live conversation on an answered call: his voice in, the voice out, until it ends."""

    def hear(self, chunk: bytes) -> None:
        """16 kHz mono 16-bit audio from the call; safe from any thread."""
        ...

    def hang_up(self) -> None:
        """He ended the call (or the line dropped): the conversation stops at once."""
        ...

    async def converse(self) -> str:
        """Run the conversation on the call's own loop; returns how it ended, for the log."""
        ...


StartTalk = Callable[[AudioPort], LiveTalk]
"""Builds the conversation once he answers, around the call's own audio."""


@runtime_checkable
class LiveCaller(Protocol):
    def talk(self, start: StartTalk, *, ring_seconds: int) -> CallResult:
        """Ring the target; when answered, bridge the call to `start(audio)` until it ends.

        Blocks for the whole call. Never raises: a failure is a FAILED result with a reason.
        """
        ...

"""A real phone call to the owner, from the assistant's own Telegram account.

The target is fixed when the caller is built (the configured `call_target`), so nothing that
holds a caller can ring anyone else. One call plays the given audio, pauses and plays it once
more, then hangs up.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol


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

"""Several computers hear the same name; the main one picks the single computer that answers.

No sound is sent: only the name, how loud it was and how long ago it was heard. The first to ask
opens a short round; when it closes the loudest wins, and near ties go to the computer he used
last. While a talk is open anywhere, no other computer answers.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

ROUND_S = 0.25
LATE_S = 1.5
STALE_MS = 2_000
TIE = 0.10
"""Within a tenth of the loudest counts as equally loud: microphones differ more than that."""
TALK_MAX_S = 600.0

ELSEWHERE = "another computer is answering"
OPEN_TALK = "a talk is open on another computer"
TOO_OLD = "the name was heard too long ago"


@dataclass(frozen=True, slots=True)
class Verdict:
    answer: bool
    why: str = ""


@dataclass
class _Round:
    opened: float
    bids: dict[str, float] = field(default_factory=dict)
    winner: str = ""


class WakeDesk:
    def __init__(
        self,
        reachable: Callable[[], set[str]],
        here: str,
        *,
        round_s: float = ROUND_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._reachable = reachable
        """The other computers connected now: with none there is nobody to wait for."""
        self._here = here
        self._round_s, self._clock = round_s, clock
        self._changed = threading.Condition()
        self._round: _Round | None = None
        self._talk: tuple[str, float] | None = None
        self._last_used = here

    def used(self, who: str) -> None:
        with self._changed:
            self._last_used = who

    def ask(self, who: str, loudness: float, age_ms: float) -> Verdict:
        """Whether `who` answers. Takes at most one round."""
        if not math.isfinite(age_ms) or not 0 <= age_ms <= STALE_MS:
            return Verdict(False, TOO_OLD)
        level = min(1.0, max(0.0, loudness)) if math.isfinite(loudness) else 0.0
        with self._changed:
            holder = self._holder()
            if holder and holder != who:
                return Verdict(False, OPEN_TALK)
            if holder:  # its own talk is still open
                return Verdict(True)
            now = self._clock()
            found = self._round
            if found is not None and found.winner and now - found.opened < LATE_S:
                return self._verdict(found, who)  # it heard the same call, a little later
            if found is None or found.winner:
                found = self._round = _Round(now)
            found.bids[who] = max(level, found.bids.get(who, 0.0))
            self._changed.notify_all()
            self._wait(found)
            return self._verdict(found, who)

    def opened(self, who: str) -> Verdict:
        """A talk he opened by hand (the button, a clap): it counts, unless one is open."""
        with self._changed:
            holder = self._holder()
            if holder and holder != who:
                return Verdict(False, OPEN_TALK)
            self._start(who)
            return Verdict(True)

    def done(self, who: str) -> None:
        with self._changed:
            if self._talk is not None and self._talk[0] == who:
                self._talk = None

    # --- inside, with the lock held -----------------------------------------------------------

    def _wait(self, found: _Round) -> None:
        while not found.winner:
            left = found.opened + self._round_s - self._clock()
            expected = self._reachable() | {self._here}
            if left <= 0 or expected <= set(found.bids):
                found.winner = self._pick(found.bids)
                self._start(found.winner)
                self._changed.notify_all()
                return
            self._changed.wait(left)

    def _pick(self, bids: dict[str, float]) -> str:
        loudest = max(bids.values())
        near = [who for who, level in bids.items() if level >= loudest * (1 - TIE)]
        if self._last_used in near:
            return self._last_used
        return max(near, key=lambda who: (bids[who], who == self._here, who))

    def _start(self, who: str) -> None:
        self._talk = (who, self._clock())
        self._last_used = who

    def _holder(self) -> str:
        """The computer with an open talk; one that is gone, or silent for ages, has none."""
        if self._talk is None:
            return ""
        who, since = self._talk
        gone = who != self._here and who not in self._reachable()
        if gone or self._clock() - since > TALK_MAX_S:
            self._talk = None
            return ""
        return who

    def _verdict(self, found: _Round, who: str) -> Verdict:
        return Verdict(True) if found.winner == who else Verdict(False, ELSEWHERE)

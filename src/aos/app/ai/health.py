"""Which models are failing right now, so the ladder can stop calling them.

An in-memory record, updated only when a call happens: no thread, no timer,
no work at import. A model that fails or times out `failures` times within the
window, with no answer since, cools down; the ladder skips it while healthier
rungs exist. After the cooldown it is tried once more: an answer clears it, a
failure sends it straight back to cooling.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable

from aos.domain.ai.usage import Attempt, Outcome

MINUTE = 60.0
EVAL_LABEL = "eval:"
"""Ledger rows from an evaluation run; they never cool or clear a model for live work."""


class ModelHealthTracker:
    def __init__(
        self,
        *,
        failures: int = 3,
        window_min: float = 15,
        cooldown_min: float = 10,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._limit = failures
        self._window = window_min * MINUTE
        self._cooldown = cooldown_min * MINUTE
        self._clock = clock
        self._failed: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def failed(self, ref: str, at: float | None = None) -> None:
        """A failure or a timeout. A missing key is not one and never comes here."""
        moment = self._clock() if at is None else at
        with self._lock:
            kept = [t for t in self._failed.get(ref, []) if moment - t < self._window]
            self._failed[ref] = [*kept, moment]

    def answered(self, ref: str) -> None:
        with self._lock:
            self._failed.pop(ref, None)

    def cooling(self, ref: str) -> bool:
        now = self._clock()
        with self._lock:
            recent = [t for t in self._failed.get(ref, []) if now - t < self._window]
            return len(recent) >= self._limit and now - recent[-1] < self._cooldown

    def last_failure(self, ref: str) -> float:
        """When the model last failed; 0 if it never has."""
        with self._lock:
            times = self._failed.get(ref)
            return times[-1] if times else 0.0

    def seed(self, attempts: Iterable[Attempt]) -> None:
        """Replay recent ledger rows, oldest first, so a restart does not forget.

        Evaluation rows are left out: a benchmark that forces a failing model must not cool it
        for live work.
        """
        live = (a for a in attempts if not a.member.startswith(EVAL_LABEL))
        for attempt in sorted(live, key=lambda a: a.at):
            ref = f"{attempt.provider_id}:{attempt.model_id}"
            if attempt.outcome is Outcome.OK:
                self.answered(ref)
            elif attempt.outcome in (Outcome.FAILED, Outcome.TIMEOUT):
                self.failed(ref, attempt.at.timestamp())

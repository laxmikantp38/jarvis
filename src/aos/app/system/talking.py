"""Talking mode: while the owner is in a discussion the team waits, and goes on afterwards.

What counts as talking comes in from outside: an open voice talk or call (`opened`/`closed`), a
message or typing (`heard`), a goodbye (`over`). This decides when the gate (`workhold`) shuts and
opens, logs every change with its reason, and after a few seconds names whatever has not paused.
Nothing is ever killed. One thread runs while a talk is on, and none otherwise.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

from aos.common.timeutil import utc_now
from aos.common.workhold import HOLD, Hold

log = logging.getLogger(__name__)

RESUME_AFTER_S = 60.0
REPORT_AFTER_S = 5.0
ON, OVER = "Talking mode ON, team paused", "Discussion over, team resumed"
PAUSED, RESUMED = "Team paused until you say \"resume team\"", "Team resumed"
_ASKED = re.compile(
    r"^(?:@\w+[\s,:]*)?(?:please\s+)?(?P<do>pause|hold|resume|unpause|continue)\s+(?:the\s+)?team"
    r"(?:\s+work)?(?:[\s,]+(?:now|please))?[.!]*$",
    re.IGNORECASE,
)
_BYE = re.compile(
    r"^(?:ok(?:ay)?[\s,]+)?(?:thanks?(?: you)?[\s,]+)?"
    r"(?:bye(?:[\s-]?bye)?|good\s?bye|good\s?night|that'?s all|stop talking|discussion over"
    r"|bas|chalo bye|stop)(?:[\s,]+\w+)?[.!]*$",
    re.IGNORECASE,
)


def asked_for(text: str) -> str:
    """"pause" or "resume" when these words are exactly that command for the team, else ""."""
    found = _ASKED.match(text.strip())
    if found is None:
        return ""
    return "pause" if found["do"].lower() in {"pause", "hold"} else "resume"


def says_bye(text: str) -> bool:
    return _BYE.match(text.strip()) is not None


class Talking:
    def __init__(  # noqa: PLR0913 - a clock and the times, all with their usual values
        self,
        hold: Hold = HOLD,
        *,
        resume_after_s: float = RESUME_AFTER_S,
        report_after_s: float = REPORT_AFTER_S,
        auto: bool = True,
        now: Callable[[], datetime] = utc_now,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._hold = hold
        self._resume_after = resume_after_s
        self._report_after = report_after_s
        self._auto = auto
        self._now = now
        self._clock = clock
        self._change = threading.Condition(threading.RLock())
        self._open: set[str] = set()
        """Talks that are on until they say otherwise: the voice, a call."""
        self._talking = False
        self._last = 0.0
        self._forced = ""
        """"paused": by his command, until his command. "running": he wants the team on now."""
        self._shut_at = 0.0
        self._reason = ""
        self._reported = self._told = False
        self._late: list[str] = []
        self._thread: threading.Thread | None = None
        self.kick: Callable[[], object] = lambda: None
        """Starts what waited in the queue."""
        self.waiting: Callable[[], int] = lambda: 0
        """Queued jobs that wait only for the talk to end."""
        self.announce: Callable[[dict[str, Any]], object] = lambda _state: None
        self.tell: Callable[[str, str], object] = lambda _title, _body: None
        """To the owner's phone, only about a pause that held something."""

    # ------------------------------------------------------------------ what counts as talking

    def heard(self, how: str) -> None:
        """The owner typed or sent something just now."""
        with self._change:
            self._last = self._clock()
            self._begin(how)

    def opened(self, what: str) -> None:
        with self._change:
            if what not in self._open:
                self._open.add(what)
                self._last = self._clock()
                self._begin(what)

    def closed(self, what: str, *, said_bye: bool = False) -> None:
        with self._change:
            if what in self._open:
                self._open.discard(what)
                self._last = self._clock()  # the quiet time counts from the end of the talk
                if said_bye and not self._open:
                    self._end("he said bye")
                self._change.notify_all()

    def over(self, why: str) -> None:
        """He ended the discussion himself. A talk that is still open keeps it going."""
        with self._change:
            if self._talking and not self._open:
                self._end(why)

    # ------------------------------------------------------------------ his commands

    def pause_team(self, by: str = "the owner") -> str:
        with self._change:
            self._forced = "paused"
            self._shut(f"asked by {by}")
            self._publish()
        return PAUSED

    def resume_team(self, by: str = "the owner") -> str:
        """Also during a talk: the team then stays on until that talk is over."""
        with self._change:
            self._forced = "running" if self._talking else ""
            was = self._release(f"asked by {by}")
            self._publish()
        return RESUMED if was else "The team is not paused."

    def command(self, text: str, by: str) -> str:
        """The answer when the words are "pause team" or "resume team", else ""."""
        do = asked_for(text)
        if not do:
            return ""
        return self.pause_team(by) if do == "pause" else self.resume_team(by)

    def stop(self) -> None:
        """The service ends: nothing may stay suspended behind it."""
        with self._change:
            self._talking, self._forced = False, ""
            self._open.clear()
            self._hold.open()
            self._change.notify_all()

    # ------------------------------------------------------------------ inside

    def _begin(self, why: str) -> None:
        if not self._talking:
            self._talking = True
            if self._auto and not self._forced:
                self._shut(why)
            self._publish()
        self._watch()
        self._change.notify_all()

    def _end(self, why: str) -> None:
        self._talking = False
        if self._forced == "running":
            self._forced = ""
        if not self._forced:
            self._release(why)
        self._publish()
        self._change.notify_all()

    def _shut(self, why: str) -> None:
        if self._hold.shut:
            self._reason = why
            return
        self._hold.close(self._now())
        self._shut_at, self._reason = self._clock(), why
        self._reported = self._told = False
        self._late = []
        log.info("team paused: %s", why)
        self._watch()

    def _release(self, why: str) -> bool:
        if not self._hold.shut:
            return False
        lasted = self._clock() - self._shut_at
        self._hold.open()
        log.info("team resumed after %.0f s: %s", lasted, why)
        self._safely(self.kick)
        if self._told and self._forced != "paused":
            self._safely(lambda: self.tell(OVER, f"After {lasted:.0f} s."))
        return True

    def _watch(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="talking", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while True:
            with self._change:
                if self._hold.shut:
                    self._look()
                quiet = self._clock() - self._last
                if self._talking and not self._open and quiet >= self._resume_after:
                    self._end(f"quiet for {self._resume_after:.0f} s")
                settling = self._hold.shut and (not self._reported or bool(self._late))
                if not self._talking and not settling:
                    self._thread = None
                    return
                self._change.wait(self._pause_s(settling))

    def _pause_s(self, settling: bool) -> float:
        """Until something can change by itself; a new event wakes it earlier."""
        if settling:
            return min(1.0, max(0.05, self._report_after / 5))
        if self._open:
            return 30.0
        return max(0.05, self._resume_after - (self._clock() - self._last))

    def _look(self) -> None:
        """A few seconds in: say what is held, and name what has not paused yet."""
        took = self._clock() - self._shut_at
        busy = self._hold.busy()
        if self._reported:
            if self._late and not busy:
                log.info("everything has paused now, after %.0f s", took)
                self._late = []
                self._publish()
            return
        if took < self._report_after:
            return
        self._reported, self._late = True, busy
        held, queued = self._hold.held(), self._safely(self.waiting) or 0
        if busy:
            log.warning("not paused after %.0f s, finishing a step: %s", took, ", ".join(busy))
        if held or busy or queued:
            parts = [f"Waiting: {', '.join(dict.fromkeys(held))}."] if held else []
            parts += [f"{queued} queued."] if queued else []
            parts += [f"Not paused yet, finishing a step: {', '.join(busy)}."] if busy else []
            self._told = True
            self._safely(lambda: self.tell(ON, " ".join(parts)))
        self._publish()

    # ------------------------------------------------------------------ what the app shows

    def as_json(self) -> dict[str, Any]:
        with self._change:
            since = self._hold.since
            return {
                "talking": self._talking,
                "paused": self._hold.shut,
                "forced": self._forced,
                "reason": self._reason if self._hold.shut else "",
                "since": since.isoformat() if since else None,
                "held": self._hold.held() if since else [],
                "not_paused": self._hold.busy() if since else [],
                "text": self._line(),
            }

    def _line(self) -> str:
        if self._hold.shut:
            return "Team paused" if self._forced == "paused" else ON
        return "Talking, team kept running" if self._forced == "running" else "Team running"

    def _publish(self) -> None:
        self._safely(lambda: self.announce(self.as_json()))

    @staticmethod
    def _safely(do: Callable[[], Any]) -> Any:
        try:
            return do()
        except Exception:  # telling is never worth breaking the talk for
            log.warning("talking mode: a follow-on failed", exc_info=True)
            return None

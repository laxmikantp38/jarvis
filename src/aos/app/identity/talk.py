"""The speaker check inside a talk that is already open.

The voice hands over the microphone sound it is sending anyway. Once there is enough speech one
check runs in its own thread, at most every 30 s, and its result becomes a short note for the
member. Nothing is kept after the talk.

`guard_private` can only take things away: until the owner's voice is recognised, private
memory, business data, approvals and actions on the computer are not offered by voice. Every
approval and permission rule still applies in full to the owner too.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from aos.app.identity.engine import IdentityEngine, Spoken
from aos.app.identity.listening import PhraseTap
from aos.app.identity.speech import BYTES_PER_S
from aos.domain.identity.decision import Identity, Status
from aos.domain.identity.people import Role
from aos.ports.identity import StoreLocked

log = logging.getLogger(__name__)

FIRST_AFTER_S = 3.0
"""Sound to collect before the first look."""
RETRY_AFTER_S = 2.0
"""More sound to collect when there was too little speech in it."""
KEEP_S = 10.0
EVERY_S = 30.0
OPEN_TOOLS = frozenset({"stand_by", "story_time"})
"""What anybody may use while the guard is on: the voice goes quiet, or tells a child a story."""
REFUSED = (
    "not available: only the owner's recognised voice may use this. Say politely that he can "
    "use the app on the computer instead"
)
_GUARDED = (
    " Give polite general help only: no private memory, no business information, no approvals "
    "and nothing on the computer."
)
_SILENTLY = " Do not reply to this note or mention it.)"


def note_for(who: Identity, guarded: bool) -> str:
    """The line the member reads. A name only when the check recognised one."""
    if who.status is Status.RECOGNISED:
        said = f"this sounds like {who.name} ({who.role}), {who.confidence} confidence"
    elif who.status is Status.UNCERTAIN:
        said = "unknown speaker (the check is not certain)"
    else:
        said = "unknown speaker"
    return (
        f"(Speaker check: {said}. It is a convenience and approves nothing."
        f"{_GUARDED if guarded else ''}{_SILENTLY}"
    )


def speaker_line(who: Identity | None, owner: str) -> str:
    """Who is speaking, for the team's facts; "" without a result. No score ever goes in."""
    if who is None or who.status in (Status.UNAVAILABLE, Status.NOT_ENOUGH):
        return ""
    if who.status is not Status.RECOGNISED:
        return "unknown speaker"
    if who.role == Role.OWNER.value:
        return f"recognised by voice as the owner, {owner}"
    return f"recognised by voice as {who.name} ({who.role}), not the owner"


def _thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="speaker-check", daemon=True).start()


class TalkIdentity:
    def __init__(
        self,
        engine: IdentityEngine,
        guard_private: bool = False,
        clock: Callable[[], float] = time.monotonic,
        start: Callable[[Callable[[], None]], None] = _thread,
        tap: PhraseTap | None = None,
    ) -> None:
        self.engine = engine
        self._tap = tap
        self.guard = guard_private
        self._clock = clock
        self._start = start
        self._lock = threading.Lock()
        self._talk = 0
        """Which talk this is, so a check that ends after its talk is thrown away."""
        self._open = self._active = self._busy = False
        self._audio = bytearray()
        self._wanted_s = FIRST_AFTER_S
        self._checked_at: float | None = None
        self._latest: Identity | None = None
        self._epoch = 0
        self._note = ""
        self._told: tuple[str, str] | None = None
        self._stranger = False
        self.moved: Callable[[], None] = lambda: None
        """Called (from the check's thread) when `someone_else` changed during a talk."""

    # ------------------------------------------------------------------ the talk

    def opened(self) -> None:
        """A talk begins. Costs one look for a file when nobody has enrolled."""
        active = self.guard or self.engine.store.exists()
        with self._lock:
            self._reset()
            self._open, self._active = True, active

    def closed(self) -> None:
        with self._lock:
            self._reset()
            self._open = self._active = False
        self.engine.release()

    def _reset(self) -> None:
        self._talk += 1
        self._busy = False
        self._audio = bytearray()
        self._wanted_s = FIRST_AFTER_S
        self._checked_at = self._latest = self._told = None
        self._note = ""
        self._stranger = False

    def takes(self, chunk: bytes) -> bool:
        """Every microphone chunk, before anything else hears it: True while an enrolment
        phrase is being read, and the chunk is then used up."""
        return self._tap is not None and self._tap.take(chunk)

    def heard(self, chunk: bytes) -> None:
        """Microphone sound of the open talk. Quick: the work happens in a thread."""
        with self._lock:
            if not self._active:
                return
            self._audio += chunk
            extra = len(self._audio) - int(KEEP_S) * BYTES_PER_S
            if extra > 0:
                del self._audio[:extra]
            waited = self._checked_at is None or self._clock() - self._checked_at >= EVERY_S
            if self._busy or not waited or len(self._audio) < self._wanted_s * BYTES_PER_S:
                return
            self._busy = True
            pcm, talk, epoch = bytes(self._audio), self._talk, self.engine.epoch
        self._start(lambda: self._check(pcm, talk, epoch))

    def _check(self, pcm: bytes, talk: int, epoch: int) -> None:
        stranger = False
        try:
            who = self.engine.identify(pcm)
            stranger = self._not_owner(who)
        except StoreLocked:
            who = Identity(Status.UNAVAILABLE)
        except Exception as failure:  # the talk goes on without a check
            log.warning("the speaker check failed (%s)", type(failure).__name__)
            who = Identity(Status.UNAVAILABLE)
        with self._lock:
            if talk != self._talk:
                return
            self._busy = False
            if who.status is Status.NOT_ENOUGH:
                self._wanted_s = min(len(pcm) / BYTES_PER_S + RETRY_AFTER_S, KEEP_S)
                if len(pcm) >= int(KEEP_S) * BYTES_PER_S:
                    del self._audio[: int(RETRY_AFTER_S) * BYTES_PER_S]
                return
            self._audio, self._wanted_s = bytearray(), FIRST_AFTER_S
            self._checked_at = self._clock()
            self._latest, self._epoch = who, epoch
            failed = who.status is Status.UNAVAILABLE
            moved = not failed and stranger != self._stranger  # a failed check says nothing new
            if moved:
                self._stranger = stranger
            told = (who.status.value, who.profile_id)
            if self._told != told and not (failed and not self.guard):
                self._told = told
                self._note = note_for(who, self.guard and not self._is_owner())
        if moved:
            self.moved()

    def _not_owner(self, who: Identity) -> bool:
        """A result that speaks against the owner. Not checked, or him not enrolled, does not."""
        if who.status is Status.RECOGNISED:
            return who.role != Role.OWNER.value
        return who.status in (Status.UNKNOWN, Status.UNCERTAIN) and self.engine.knows_owner()

    # ------------------------------------------------------------------ what the voice asks

    def take_note(self) -> str:
        """A new result for the member, once; "" when nothing changed."""
        with self._lock:
            note, self._note = self._note, ""
            return note if self._epoch == self.engine.epoch else ""

    @property
    def speaker(self) -> Identity | None:
        """The latest result of this talk; None before one, or after the profiles changed."""
        with self._lock:
            return self._latest if self._epoch == self.engine.epoch else None

    def may_be_owner(self) -> bool:
        """For the manner only, never for access: False once a check heard somebody else."""
        with self._lock:
            return not (self._stranger and self._epoch == self.engine.epoch)

    def _is_owner(self) -> bool:
        who = self._latest
        return (
            who is not None
            and self._epoch == self.engine.epoch
            and who.status is Status.RECOGNISED
            and who.role == Role.OWNER.value
        )

    def withholds_private(self) -> bool:
        """True while private memory and business data must be kept out of this talk."""
        with self._lock:
            return self.guard and not self._is_owner()

    def refuses(self, tool: str) -> str:
        """Why this tool is not offered to this speaker now, or "" (nothing is granted by it)."""
        return REFUSED if tool not in OPEN_TOOLS and self.withholds_private() else ""

    def who_spoke(self, pcm: bytes) -> list[Spoken]:
        """Who spoke when, in sound from the open talk; nothing when no talk is open."""
        return self.engine.who_spoke(pcm) if self._open else []

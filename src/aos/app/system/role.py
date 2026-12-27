"""Which computer is the main one: exactly one copy is active, the others stand by.

All copies share one Telegram bot, and Telegram lets only one of them read it. That is the lock:
a probe is a long poll that never confirms an offset, so no message is lost. A "conflict" means
another copy is reading; a quiet full wait means nobody is. Nothing here touches the network or
the clock itself: the probe, clock, waiting and state file are all handed in.

`active` does everything; `standby` answers on this computer only and posts nothing; `checking`
is the short time before the answer is known, and behaves like standby.
"""

from __future__ import annotations

import json
import logging
import random
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

log = logging.getLogger(__name__)

PROBE_WAIT = 20.0
START_DELAY = 8.0
"""The longest random wait before the first probe, so two computers booting together differ."""
PENDING_PAUSE = 5.0
STUCK_AFTER = timedelta(seconds=15)
"""Messages still unread after this long mean nobody is reading them."""
PENDING_TRIES = 8
RECHECK_EVERY = 300.0
RECHECK_JITTER = 60.0
CONFIRM_EVERY = 60.0
IDLE_WAIT = 3600.0
STEP_DOWN_AFTER = timedelta(seconds=45)
EPISODE_GAP = timedelta(seconds=45)
"""Conflicts further apart than this are separate episodes (the library waits 30 s at most)."""
CLAIM_HOLD = timedelta(seconds=90)
"""A claim polls this long, so the old copy has seen 45 s of unbroken conflict and stopped."""
CLAIM_LIMIT = timedelta(seconds=150)
NO_YIELD = timedelta(seconds=180)

STANDBY_REFUSAL = "This computer is on standby; only the main computer publishes or posts."
CHECKING_REFUSAL = (
    "Still checking whether this is the main computer; nothing is published until then."
)


class Role(StrEnum):
    ACTIVE = "active"
    STANDBY = "standby"
    CHECKING = "checking"


class Answer(StrEnum):
    FREE = "free"
    TAKEN = "taken"
    PENDING = "pending"
    """An early answer (usually unread messages): it says nothing yet."""
    OFFLINE = "offline"


@dataclass(frozen=True, slots=True)
class Probed:
    answer: Answer
    first_update: int | None = None
    """The oldest unread message's number, when there was one."""


Probe = Callable[[float], Probed]


class RoleStore:
    """The last known role, in a small file, for a start with no network."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> Role | None:
        try:
            role = Role(json.loads(self._path.read_text(encoding="utf-8"))["role"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return None if role is Role.CHECKING else role

    def save(self, role: Role) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps({"role": role.value}), encoding="utf-8")
        except OSError:
            log.warning("could not keep the role in %s", self._path, exc_info=True)


class RoleKeeper:
    def __init__(  # noqa: PLR0913 - everything it touches is handed in
        self,
        *,
        setting: str,
        probe: Probe | None,
        store: RoleStore,
        now: Callable[[], datetime],
        computer: str,
        announce: Callable[[dict[str, object]], None] = lambda _data: None,
        wait: Callable[[float], bool] | None = None,
        jitter: Callable[[float, float], float] = random.uniform,
    ) -> None:
        self._setting = setting
        self._probe = probe
        self._store = store
        self._now = now
        self.computer = computer
        self._announce = announce
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._wait = wait or self._stop.wait
        """Sleeps; True when the keeper is stopping."""
        self._jitter = jitter
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        last = store.load()
        if setting == Role.ACTIVE:
            self._role = Role.ACTIVE
        elif setting == Role.STANDBY:
            self._role = Role.STANDBY
        else:
            self._role = last or Role.ACTIVE
        self.standby_since: datetime | None = now() if self._role is Role.STANDBY else None
        self._starting = False
        self._confirmed = probe is None
        self._next_check: datetime | None = None
        self._claim_wanted = False
        self._claimed = False
        self._no_yield_until: datetime | None = None
        self._conflict_first: datetime | None = None
        self._conflict_last: datetime | None = None
        self._conflict_logged = False

    # --- what the rest of the system asks -------------------------------------

    @property
    def role(self) -> Role:
        return self._role

    @property
    def active(self) -> bool:
        return self._role is Role.ACTIVE

    def holds(self, created_at: datetime) -> bool:
        """Whether a queued job waits for promotion: what was queued before this copy stood
        by. What he asks for here afterwards still runs."""
        if self.active:
            return False
        since = self.standby_since
        return since is None or created_at <= since

    def refusal(self) -> str | None:
        """Why nothing may be published or posted from here now; None when it may."""
        if self.active:
            return None
        return CHECKING_REFUSAL if self._role is Role.CHECKING else STANDBY_REFUSAL

    def as_json(self) -> dict[str, object]:
        return {"role": self._role.value, "setting": self._setting, "computer": self.computer}

    def took_over(self) -> bool:
        """True once, after a claim made this the main computer."""
        with self._lock:
            done, self._claimed = self._claimed, False
            return done

    # --- the owner ------------------------------------------------------------

    def take_over(self) -> tuple[bool, str]:
        with self._lock:
            if self._setting == Role.STANDBY:
                return False, (
                    'This computer is fixed to standby by [system] role in config.toml; '
                    'set it to "auto" first.'
                )
            if self.active:
                return True, "This is already the main computer."
            self._no_yield_until = self._now() + NO_YIELD
            self._claim_wanted = True
            self._starting = False
            self._set(Role.CHECKING, "take over asked")
        self._wake.set()
        return True, "Taking over. It takes about two minutes for the other computer to let go."

    # --- what the polling tells -----------------------------------------------

    def conflict(self) -> None:
        """Another copy is reading the bot. Only an unbroken run of these demotes."""
        with self._lock:
            now = self._now()
            if self._conflict_last is None or now - self._conflict_last > EPISODE_GAP:
                self._conflict_first = None
            self._conflict_first = self._conflict_first or now
            self._conflict_last = now
            if not self._conflict_logged:
                self._conflict_logged = True
                log.warning("another copy is reading the same Telegram bot")
            if self._setting != "auto" or not self.active:
                return
            if self._no_yield_until is not None and now < self._no_yield_until:
                return
            if now - self._conflict_first >= STEP_DOWN_AFTER:
                self._set(Role.STANDBY, "another computer took over")
                self._next_check = now + timedelta(seconds=self._recheck_delay())
                self._wake.set()

    def polled(self) -> None:
        """A poll was answered: any run of conflicts is over."""
        with self._lock:
            self._conflict_first = self._conflict_last = None
            self._conflict_logged = False

    def interrupted(self) -> None:
        """A poll failed for another reason (no network), so the run of conflicts is broken."""
        with self._lock:
            self._conflict_first = self._conflict_last = None

    # --- the thread -----------------------------------------------------------

    def begin(self) -> None:
        """Called once by the service before anything runs: the role is not known yet."""
        with self._lock:
            if self._probe is None or self._setting != "auto":
                return
            self._starting = True
            self.standby_since = None
            self._set(Role.CHECKING, "starting")

    def start(self) -> None:
        if self._probe is None:
            return
        self._thread = threading.Thread(target=self._run, name="role", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                delay = self.step()
            except Exception:  # the role watch must not die; try again later
                log.exception("the role check failed")
                delay = CONFIRM_EVERY
            self._wake.wait(delay)
            self._wake.clear()

    def step(self) -> float:
        """Do whatever is due now; returns how long until the next look."""
        if self._probe is None:
            return IDLE_WAIT
        if self._claim_wanted:
            self._claim()
        elif self._starting:
            self._decide_start()
        elif self._setting != "auto":
            return IDLE_WAIT
        elif self._role is Role.STANDBY:
            return self._recheck()
        elif not self._confirmed:
            return self._confirm()
        if self._role is Role.STANDBY:
            return self._until_check()
        return IDLE_WAIT if self._confirmed else CONFIRM_EVERY

    # --- deciding ---------------------------------------------------------------

    def _decide_start(self) -> None:
        if self._wait(self._jitter(0.0, START_DELAY)):
            return
        answer = self._verdict()
        with self._lock:
            if not self._starting:  # he asked to take over meanwhile
                return
            self._starting = False
            if answer is Answer.TAKEN:
                self._confirmed = True
                self._stand_by("another computer is the main one")
            elif answer is Answer.FREE:
                self._confirmed = True
                self._set(Role.ACTIVE, "no other computer is running")
            else:  # offline: as it was; first run, active, so local alarms ring
                last = self._store.load() or Role.ACTIVE
                if last is Role.STANDBY:
                    self._stand_by("no connection; as last time")
                else:
                    self._set(Role.ACTIVE, "no connection; as last time")

    def _confirm(self) -> float:
        """Started offline: ask again until there is a connection."""
        answer = self._verdict()
        with self._lock:
            if self._claim_wanted:
                return 0.0
            if answer is Answer.OFFLINE:
                return CONFIRM_EVERY
            self._confirmed = True
            if answer is Answer.TAKEN and self.active:
                # Its own polling also conflicts; the other copy was here first.
                self._stand_by("another computer is the main one")
                return self._until_check()
        return IDLE_WAIT

    def _recheck(self) -> float:
        now = self._now()
        if self._next_check is not None and now < self._next_check:
            return self._until_check()
        free = self._verdict() is Answer.FREE
        if free and not self._wait(PENDING_PAUSE):
            free = self._verdict() is Answer.FREE
        with self._lock:
            if self._claim_wanted:
                return 0.0
            if free and self._role is Role.STANDBY:
                self._confirmed = True
                self._set(Role.ACTIVE, "the main computer is gone")
                return IDLE_WAIT
            self._next_check = self._now() + timedelta(seconds=self._recheck_delay())
        return self._until_check()

    def _claim(self) -> None:
        """Keep reading, without yielding and without confirming anything, until the old
        copy has had time to step down.

        The old copy only steps down after an unbroken run of conflicts, so a lost connection
        starts the hold again. Without a whole hold by the limit nothing says it let go: this
        copy goes back to standby, where it may not publish, and the usual recheck promotes it
        once nobody else is reading."""
        assert self._probe is not None  # noqa: S101 - checked by the caller
        began = self._now()
        held_from: datetime | None = began
        while True:
            answer = self._probe(PROBE_WAIT).answer
            now = self._now()
            if answer is Answer.OFFLINE:
                held_from = None
            elif held_from is None:
                held_from = now
            held = held_from is not None and now - held_from >= CLAIM_HOLD
            if (held and answer is Answer.FREE) or now - began >= CLAIM_LIMIT:
                break
            if self._wait(1.0):
                return
        with self._lock:
            self._claim_wanted = False
            if not held:
                self._no_yield_until = None
                self._set(Role.STANDBY, "the connection was lost, so it could not take over")
                self._next_check = self._now() + timedelta(seconds=CONFIRM_EVERY)
                return
            self._claimed = True
            self._confirmed = True
            self.polled()
            self._set(Role.ACTIVE, "taken over")

    def _verdict(self) -> Answer:
        """Probe until the answer means something."""
        assert self._probe is not None  # noqa: S101 - checked by the caller
        first: int | None = None
        since = self._now()
        for _ in range(PENDING_TRIES):
            probed = self._probe(PROBE_WAIT)
            if probed.answer is not Answer.PENDING:
                return probed.answer
            if probed.first_update is not None:
                if first is None:
                    first, since = probed.first_update, self._now()
                elif probed.first_update != first:
                    return Answer.TAKEN  # someone is confirming them
                elif self._now() - since >= STUCK_AFTER:
                    return Answer.FREE  # they sit unread
            if self._wait(PENDING_PAUSE):
                break
        return Answer.OFFLINE

    # --- changing -----------------------------------------------------------------

    def _stand_by(self, reason: str) -> None:
        self._set(Role.STANDBY, reason)
        self._next_check = self._now() + timedelta(seconds=self._recheck_delay())

    def _recheck_delay(self) -> float:
        return RECHECK_EVERY + self._jitter(-RECHECK_JITTER, RECHECK_JITTER)

    def _until_check(self) -> float:
        if self._next_check is None:
            return 0.0
        return max(0.0, (self._next_check - self._now()).total_seconds())

    def _set(self, role: Role, reason: str) -> None:
        if role is self._role:
            return
        self._role = role
        if role is Role.STANDBY:
            self.standby_since = self.standby_since or self._now()
        elif role is Role.ACTIVE:
            self.standby_since = None
        if role is not Role.CHECKING:
            self._store.save(role)
        log.info("this computer is now %s: %s", role.value, reason)
        says = {
            Role.ACTIVE: "the main computer",
            Role.STANDBY: "on standby",
            Role.CHECKING: "checking which computer is the main one",
        }[role]
        try:
            self._announce(
                {
                    "role": role.value,
                    "reason": reason,
                    "computer": self.computer,
                    "message": f"{self.computer} is {says}: {reason}.",
                }
            )
        except Exception:  # telling must never undo the change
            log.warning("could not announce the role", exc_info=True)

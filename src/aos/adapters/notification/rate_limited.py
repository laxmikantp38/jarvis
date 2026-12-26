"""A channel that will not flood the chat.

At most `limit` messages go out in each minute. The rest are held and sent as one
digest when the minute ends. A critical alarm, an approval or a reply to the owner
is never held: the limit exists to protect their attention, not to delay it.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from aos.domain.scheduling.trigger import NotificationClass
from aos.ports.channel import Channel, DeliveryResult, MessageHandler, OutboundMessage

log = logging.getLogger(__name__)

WINDOW_SECONDS = 60.0
DIGEST_LINES = 10
LINE_WIDTH = 90


class Cancellable(Protocol):
    def cancel(self) -> None: ...


Later = Callable[[float, Callable[[], None]], Cancellable | None]
"""(seconds, what to run) -> a handle to cancel it; how the digest is sent when nobody sends."""


class RateLimitedChannel:
    def __init__(
        self,
        inner: Channel,
        limit: int,
        clock: Callable[[], float],
        later: Later | None = None,
    ) -> None:
        self._inner = inner
        self._limit = max(1, limit)
        self._clock = clock
        self._later = later
        self._lock = threading.Lock()
        self._window_start = clock()
        self._sent = 0
        self._held: list[str] = []
        self._timer: Cancellable | None = None
        self._armed = False
        self._stopped = False

    @property
    def name(self) -> str:
        return self._inner.name

    @property
    def reaches_a_real_person(self) -> bool:
        return self._inner.reaches_a_real_person

    def start(self, on_message: MessageHandler) -> None:
        with self._lock:
            self._stopped = False  # it may be started again after standby
        self._inner.start(on_message)

    def stop(self) -> None:
        """No more timers; whatever is held goes out while the inner channel is still up."""
        with self._lock:
            self._stopped = True
            self._armed = False
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            lines, self._held = self._held, []
        if lines:
            self._inner.send(_digest_message(lines))
        self._inner.stop()

    def __getattr__(self, attribute: str) -> Any:
        """Anything else the real channel offers passes straight through."""
        return getattr(self._inner, attribute)

    def send_file(self, path: Path, caption: str = "") -> DeliveryResult:
        return self._inner.send_file(path, caption)  # type: ignore[attr-defined,no-any-return]

    def send(self, message: OutboundMessage) -> DeliveryResult:
        if message.urgent or message.notification_class is NotificationClass.CRITICAL:
            return self._inner.send(message)
        with self._lock:
            digest = self._roll_window()
            allowed = self._stopped or self._sent < self._limit
            if allowed:
                self._sent += 1
            else:
                self._held.append(_line(message))
                self._arrange_digest()
        self._send_digest(digest)
        if allowed:
            return self._inner.send(message)
        return DeliveryResult(self.name, delivered=True, detail="held for the digest")

    def tick(self) -> None:
        """Called when a minute may have ended, so held messages are not stranded."""
        with self._lock:
            self._armed = False
            self._timer = None
            digest = self._roll_window()
            if self._held:
                self._arrange_digest()
        self._send_digest(digest)

    # --- the window ------------------------------------------------------

    def _roll_window(self) -> list[str] | None:
        """A new minute: the lines the last one held, to go out first. Call under the lock."""
        now = self._clock()
        if now - self._window_start < WINDOW_SECONDS:
            return None
        self._window_start, self._sent = now, 0
        if not self._held:
            return None
        lines, self._held = self._held, []
        self._sent += 1
        return lines

    def _send_digest(self, lines: list[str] | None) -> None:
        """Sent outside the lock, because the wire can be slow; kept if it fails."""
        if not lines:
            return
        result = self._inner.send(_digest_message(lines))
        if result.delivered:
            return
        log.warning("digest not delivered: %s", result.detail)
        with self._lock:
            self._held = lines + self._held
            self._sent = max(0, self._sent - 1)
            self._arrange_digest()

    def _arrange_digest(self) -> None:
        """One timer at most, and none once stopped. Call under the lock."""
        if self._later is None or self._armed or self._stopped:
            return
        self._armed = True
        remaining = max(0.0, WINDOW_SECONDS - (self._clock() - self._window_start))
        self._timer = self._later(remaining + 0.05, self.tick)


def _line(message: OutboundMessage) -> str:
    text = message.rendered()
    return text.splitlines()[0][:LINE_WIDTH] if text else ""


def _digest(lines: list[str]) -> str:
    shown = lines[:DIGEST_LINES]
    more = len(lines) - len(shown)
    head = f"{len(lines)} more updates while it was busy:"
    tail = [f"...and {more} more."] if more > 0 else []
    return "\n".join([head, *(f"- {line}" for line in shown), *tail])


def _digest_message(lines: list[str]) -> OutboundMessage:
    return OutboundMessage(
        dedupe_key=f"digest:{uuid4().hex}",
        title="",
        body=_digest(lines),
        notification_class=NotificationClass.NORMAL,
    )


def run_later(seconds: float, work: Callable[[], None]) -> Cancellable:
    """The real scheduler for a digest: a daemon timer that never holds the process open."""
    timer = threading.Timer(seconds, work)
    timer.daemon = True
    timer.start()
    return timer

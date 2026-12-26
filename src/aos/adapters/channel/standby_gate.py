"""A channel that exists only on the main computer.

On standby it does not connect, so nothing is polled, and every send says it did not go out, so
the next channel (the console) takes the message. `sync` follows the role; the service calls it.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from aos.ports.channel import Channel, DeliveryResult, MessageHandler, OutboundMessage

log = logging.getLogger(__name__)

RETRY_SECONDS = 60.0
"""A connection that failed to open (no network) is tried again after this."""
ON_STANDBY = "this computer is on standby"
_SENDS = frozenset({"send_file", "send_voice_note", "send_card"})


class StandbyGate:
    def __init__(
        self,
        inner: Channel,
        active: Callable[[], bool],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._inner = inner
        self._active = active
        self._clock = clock
        self._handler: MessageHandler | None = None
        self._running = False
        self._retry_at = 0.0

    @property
    def name(self) -> str:
        return self._inner.name

    @property
    def reaches_a_real_person(self) -> bool:
        return self._inner.reaches_a_real_person

    @property
    def standby(self) -> bool:
        return not self._active()

    def start(self, on_message: MessageHandler) -> None:
        self._handler = on_message
        self.sync()

    def sync(self) -> None:
        """Connect or disconnect to match the role. A failed connection never stops the service."""
        handler = self._handler
        if handler is None:
            return
        if not self._active():
            if self._running:
                self._running = False
                self._inner.stop()
            return
        if self._running or self._clock() < self._retry_at:
            return
        try:
            self._inner.start(handler)
        except Exception as failure:
            self._retry_at = self._clock() + RETRY_SECONDS
            log.warning("%s could not connect: %s", self.name, type(failure).__name__)
            self._inner.stop()
            return
        self._running = True

    def stop(self) -> None:
        self._handler = None
        if self._running:
            self._running = False
            self._inner.stop()

    def send(self, message: OutboundMessage) -> DeliveryResult:
        if not self._active():
            return DeliveryResult(self.name, delivered=False, detail=ON_STANDBY)
        return self._inner.send(message)

    def __getattr__(self, attribute: str) -> Any:
        """The rest of the real channel; its other ways of sending are gated too."""
        found = getattr(self._inner, attribute)
        if attribute not in _SENDS:
            return found

        def gated(*args: Any, **kwargs: Any) -> Any:
            if not self._active():
                return DeliveryResult(self.name, delivered=False, detail=ON_STANDBY)
            return found(*args, **kwargs)

        return gated

"""The stop: a running browser call is cancelled, an idle player is paused."""

from __future__ import annotations

import threading
import time
from typing import Any

from aos.adapters.browser.media import has_player, silence
from aos.adapters.browser.session import BrowserSession, BrowserTimeout


class Window:
    def __init__(self) -> None:
        self.killed = threading.Event()
        self.browsing: Any = self
        self.pages: list[Any] = []
        self.media_page: Any = None

    def alive(self) -> bool:
        return not self.killed.is_set()

    def pump(self, milliseconds: int) -> None:
        time.sleep(0.01)

    def media_playing(self) -> bool:
        return False

    def close(self) -> None: ...

    def kill(self) -> None:
        self.killed.set()


def test_a_running_call_is_cancelled_by_ending_the_window() -> None:
    window = Window()
    session = BrowserSession(lambda: window, 600)
    failures: list[BaseException] = []

    def long_call(_: Any) -> None:
        if not window.killed.wait(5):
            return
        raise RuntimeError("target closed")

    def call() -> None:
        try:
            session.run(long_call, 10, opens=True)
        except RuntimeError as failure:
            failures.append(failure)

    caller = threading.Thread(target=call)
    caller.start()
    time.sleep(0.2)
    began = time.monotonic()
    assert silence(session).startswith("Cancelled")
    caller.join(2)
    assert not caller.is_alive() and failures and time.monotonic() - began < 2
    session.shutdown()


def test_nothing_open_stays_closed() -> None:
    session = BrowserSession(Window, 600)
    assert silence(session) == "" and not has_player(session) and not session.open


def test_a_stop_while_the_browser_is_starting_holds() -> None:
    window = Window()
    starting, go = threading.Event(), threading.Event()
    did: list[str] = []
    said: list[str] = []
    closed: list[bool] = []
    window.close = lambda: closed.append(True)  # type: ignore[method-assign]

    def start() -> Window:
        starting.set()
        go.wait(5)
        return window

    session = BrowserSession(start, 600)

    def play(name: str) -> None:
        try:
            session.run(lambda _: did.append(name), 10, opens=True)
        except BrowserTimeout as stopped:
            said.append(str(stopped))

    callers = [threading.Thread(target=play, args=(n,)) for n in ("first", "queued")]
    callers[0].start()
    assert starting.wait(5)
    callers[1].start()
    while session._jobs.empty():
        time.sleep(0.01)
    assert silence(session).startswith("Cancelled")
    go.set()
    for caller in callers:
        caller.join(5)
    assert did == [] and said == ["stopped by the owner"] * 2
    assert closed == [True] and not session.open
    session.run(lambda _: did.append("asked again"), 10, opens=True)  # a new order is not held
    assert did == ["asked again"] and silence(session) != "Cancelled"
    session.shutdown()

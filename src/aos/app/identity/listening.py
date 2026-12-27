"""Phrases for enrolment, from the service's own microphone.

The microphone belongs to the voice. While a phrase is recorded its sound goes only here: not to
the wake word, not to an online conversation, and never to disk.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from aos.app.identity.speech import BYTES_PER_S, MIN_SPEECH_S, find_speech

LONGEST_S = 15.0
PAUSE_ENDS_S = 1.2
NO_SOUND_S = 3.0
LOOK_EVERY_S = 0.2


class PhraseTap:
    def __init__(self, problem: Callable[[], str] = lambda: "The voice is not running.") -> None:
        self.why_not = problem
        self.recording = False
        self.elsewhere: tuple[Callable[[], bytes], Callable[[], None]] | None = None
        """(record, stop) of the process that has the microphone, when it is not this one."""
        self._audio = bytearray()
        self._stop = threading.Event()
        self._one = threading.Lock()

    def problem(self) -> str:
        return self.why_not()

    def take(self, chunk: bytes) -> bool:
        """Called with every microphone chunk; True when it was for a phrase and is used up."""
        if not self.recording:
            return False
        if len(self._audio) < LONGEST_S * BYTES_PER_S:
            self._audio += chunk
        return True

    def stop(self) -> None:
        self._stop.set()
        if self.elsewhere is not None:
            self.elsewhere[1]()

    def record(self) -> bytes:
        """Until the speaker pauses after a phrase, or the time is up. Empty when stopped."""
        if not self._one.acquire(blocking=False):
            return b""
        self._stop.clear()
        self._audio = bytearray()
        started = time.monotonic()
        self.recording = True
        try:
            if self.elsewhere is not None:
                heard_there = self.elsewhere[0]()
                return b"" if self._stop.is_set() else heard_there
            while not self._stop.wait(LOOK_EVERY_S):
                waited = time.monotonic() - started
                if waited > LONGEST_S or (waited > NO_SOUND_S and not self._audio):
                    break
                heard = find_speech(bytes(self._audio))
                if heard.seconds >= MIN_SPEECH_S and heard.trailing_s >= PAUSE_ENDS_S:
                    break
            return b"" if self._stop.is_set() else bytes(self._audio)
        finally:
            self.recording = False
            self._audio = bytearray()
            self._one.release()

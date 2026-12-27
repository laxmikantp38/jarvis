"""The camera, so the personal assistant can see the owner while they talk.

On unless he turns it off with the camera icon (kept across restarts). Only the newest picture is
held, in memory: nothing is recorded, written to disk or used to recognise anybody. The office
page shows it on this computer. A picture leaves this computer only during a desk talk with her, to
the live voice model he is talking to.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from aos.domain.team.members import ASSISTANT
from aos.voice_app import activity as mark

if TYPE_CHECKING:
    from aos.voice_app.conversation import Conversation
    from aos.voice_app.live import Session

log = logging.getLogger(__name__)

LOOK_EVERY_S = 1.0
WATCHED_EVERY_S = 0.16
"""While he has the camera view enlarged."""
WATCHED_FOR_S = 2.0
RETRY_S = 60.0
"""With no camera connected, how often to look for one again."""
SEND_EVERY_S = 2.0
STALE_S = 5.0
WIDTH, HEIGHT = 640, 480
QUALITY = 70
MISSING = "No camera was found. Connect one, or close the app that is using it."
SEES = (
    "You can see him now through this computer's camera: a picture arrives every few seconds. "
    "Use it when he asks what you see or when it plainly matters; otherwise do not mention it. "
    "Say only what is really in the picture, and say so when it is dark or unclear."
)


def _open(index: int) -> Any:
    import cv2

    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    camera = cv2.VideoCapture(index, backend)
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return camera


def _jpeg(image: Any) -> bytes:
    import cv2

    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
    return bytes(data) if ok else b""


class Eyes:
    """One light thread: it opens the camera, keeps the newest picture, and closes it."""

    def __init__(
        self,
        wanted: bool = True,
        index: int = 0,
        opener: Callable[[int], Any] = _open,
        encode: Callable[[Any], bytes] = _jpeg,
    ) -> None:
        self.wanted = wanted
        self.on = False
        """The camera is really open now."""
        self.problem = ""
        self._index, self._opener, self._encode = index, opener, encode
        self._latest: tuple[float, Any] | None = None
        self._watched_until = 0.0
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._closing = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        with self._lock:
            if self._closing or not self.wanted or self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
            self._thread.start()

    def set(self, wanted: bool) -> None:
        with self._lock:
            self.wanted = wanted
            if not wanted:
                self._latest, self.problem = None, ""
        self._wake.set()
        self.start()

    def close(self) -> None:
        self._closing = True
        self._wake.set()
        thread = self._thread
        if thread is not None:
            thread.join(3.0)

    def picture(self, watched: bool = False) -> bytes | None:
        """The newest picture as a JPEG; None while off, missing or too old.

        `watched`: the enlarged view asks, so pictures come faster for the next moment."""
        if watched:
            self._watched_until = time.monotonic() + WATCHED_FOR_S
        with self._lock:
            latest = self._latest if self.wanted else None
        if latest is None or time.monotonic() - latest[0] > STALE_S:
            return None
        return self._encode(latest[1]) or None

    def state(self) -> dict[str, Any]:
        return {
            "on": self.on,
            "wanted": self.wanted,
            "problem": self.problem,
            "id": f"CAM-{self._index + 1:02d}",
        }

    # ------------------------------------------------------------------ the thread

    def _run(self) -> None:
        while True:
            with self._lock:
                if self._closing or not self.wanted:
                    self._thread = None
                    return
                self._wake.clear()
            try:
                self._watch()
            except Exception:
                log.warning("the camera stopped", exc_info=True)
            with self._lock:
                self._latest = None
                lost = self.wanted and not self._closing
                self.problem = MISSING if lost else ""
            if lost:
                self._wake.wait(RETRY_S)

    def _watch(self) -> None:
        """While he wants it: one picture a second. Returns when it is off or gives nothing."""
        camera = self._opener(self._index)
        try:
            while camera.isOpened() and self.wanted and not self._closing:
                camera.grab()  # drop the one that waited in the buffer
                ok, image = camera.read()
                if not ok:
                    return
                with self._lock:
                    if self.wanted:
                        self._latest = (time.monotonic(), image)
                self.on, self.problem = True, ""
                watched = time.monotonic() < self._watched_until
                self._wake.wait(WATCHED_EVERY_S if watched else LOOK_EVERY_S)
        finally:
            self.on = False
            camera.release()


# --------------------------------------------------------------------------- in a talk


def _may_see(talk: Conversation) -> bool:
    """Only her, only at the desk, and not while somebody else may be the one talking."""
    return (
        talk.parts.eyes is not None
        and talk.member == ASSISTANT
        and talk.channel == "desk"
        and not talk.withheld()
    )


def note(talk: Conversation) -> str:
    """Added to her instruction while the camera is open."""
    eyes = talk.parts.eyes
    return SEES if eyes is not None and eyes.on and _may_see(talk) else ""


async def show(talk: Conversation, session: Session) -> None:
    """Send her the newest picture while the talk lasts. A failure never ends the talk."""
    if talk.parts.eyes is None or talk.member != ASSISTANT or talk.channel != "desk":
        return
    try:
        while True:
            eyes = talk.parts.eyes
            if talk.standing_by_at is None and _may_see(talk):
                picture = await asyncio.to_thread(eyes.picture)
                if picture and eyes.wanted:
                    await session.send_picture(picture)
            await asyncio.sleep(SEND_EVERY_S)
    except Exception:
        log.warning("the camera picture could not be sent", exc_info=True)
        talk.parts.activity.note(mark.WARN, "Camera: the picture could not be sent")


@contextlib.asynccontextmanager
async def seeing(talk: Conversation, session: Session) -> Any:
    """Runs `show` beside one live connection."""
    task = asyncio.create_task(show(talk, session))
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task

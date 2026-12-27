"""Face embeddings on this computer: OpenCV's YuNet finds faces, SFace compares them.

Off unless it is switched on in the settings and a camera is there. Images live in memory only.
There is no liveness check: a photo held up to the camera could fool it.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aos.adapters.identity.models import FACE_FINDER, FACE_MATCHER, Fetch, _fetch, checked, install
from aos.ports.identity import Frame, ModelMissing

LARGEST_SIDE = 640
FACE_SCORE = 0.8
WARM_UP_FRAMES = 5
"""The first images of a webcam are dark."""


class OpenCvFace:
    model = FACE_MATCHER.file

    def __init__(self, folder: Path, fetch: Fetch = _fetch) -> None:
        self._folder = folder
        self._fetch = fetch
        self._parts: tuple[Any, Any] | None = None
        self._lock = threading.Lock()

    def installed(self) -> bool:
        return all((self._folder / m.file).is_file() for m in (FACE_FINDER, FACE_MATCHER))

    def install(self) -> None:
        for model in (FACE_FINDER, FACE_MATCHER):
            install(model, self._folder, self._fetch)

    def embed(self, frame: Frame) -> list[tuple[float, ...]]:
        import cv2

        height, width = frame.shape[:2]
        scale = min(1.0, LARGEST_SIDE / max(height, width))
        image = cv2.resize(frame, (int(width * scale), int(height * scale)))
        with self._lock:
            if self._parts is None:
                self._parts = self._load()
            finder, matcher = self._parts
            finder.setInputSize((image.shape[1], image.shape[0]))
            _, faces = finder.detect(image)
            return [
                tuple(float(x) for x in matcher.feature(matcher.alignCrop(image, face))[0])
                for face in (faces if faces is not None else [])
            ]

    def _load(self) -> tuple[Any, Any]:
        finder, matcher = (str(checked(m, self._folder)) for m in (FACE_FINDER, FACE_MATCHER))
        try:
            import cv2

            return (
                cv2.FaceDetectorYN.create(finder, "", (320, 320), FACE_SCORE),
                cv2.FaceRecognizerSF.create(matcher, ""),
            )
        except Exception as failure:
            raise ModelMissing("The face recognition model could not be loaded.") from failure

    def release(self) -> None:
        with self._lock:
            self._parts = None


def _open_camera(index: int) -> Any:
    import cv2

    return cv2.VideoCapture(index)


class OpenCvCamera:
    """One webcam, open only for the moment a picture is taken."""

    def __init__(
        self, enabled: bool, index: int = 0, opener: Callable[[int], Any] = _open_camera
    ) -> None:
        self.on = False
        self._enabled = enabled
        self._index = index
        self._opener = opener
        self._found: bool | None = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        """Switched on and a camera answers. Looked for once; never touched while off."""
        if not self._enabled:
            return False
        if self._found is None:
            self._found = self.frame() is not None
        return self._found

    def frame(self) -> Frame | None:
        if not self._enabled:
            return None
        with self._lock:
            self.on = True
            camera = None
            try:
                camera = self._opener(self._index)
                if not camera.isOpened():
                    return None
                image = None
                for _ in range(WARM_UP_FRAMES):
                    ok, taken = camera.read()
                    image = taken if ok else image
                return image
            except Exception:
                return None
            finally:
                if camera is not None:
                    camera.release()
                self.on = False

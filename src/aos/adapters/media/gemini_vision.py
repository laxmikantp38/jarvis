"""Picture and video understanding with Google Gemini, and a vision that falls back to it.

Used as the backup reader when NVIDIA's vision endpoint is down (seen 2026-12-23: a 503
"content safety screening is temporarily unavailable" for hours). Frames are sampled the
same way as for NVIDIA and sent as inline JPEGs. The key stays in the keyring.
"""

from __future__ import annotations

import json
import logging
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from aos.adapters.media.hosted import call, dig
from aos.adapters.media.nvidia_vision import _inline, sample_frames
from aos.ports.media import MediaError, Vision

log = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta/models"
MODEL = "gemini-3.5-flash"
LITE = "gemini-3.5-flash-lite"
MAX_IMAGES = 6
TIMEOUT = 45.0
FRAMES = 6
REST_S = 600.0
"""How long a reader is passed over after failing at something another one could do."""
BOX = "[x0, y0, x1, y1]"
NAMED_BOX = '{"left": x0, "top": y0, "right": x1, "bottom": y1}'
"""Gemini answers a bare list as y, x, y, x whatever it is told (seen 2026-12-27), so its
boxes are asked for with each side named."""

Post = Callable[[str, dict[str, str], bytes, float], bytes]


class GeminiVision:
    """Implements Vision."""

    def __init__(
        self, key: Callable[[], str], model: str = MODEL, post: Post | None = None
    ) -> None:
        self._key = key
        self._model = model
        self._post = post or call

    def describe(self, images: tuple[Path, ...], question: str) -> str:
        if not images:
            msg = "there is no picture to look at"
            raise MediaError(msg)
        key = self._key()
        if not key:
            msg = "no Gemini key is stored (gemini_api_key)"
            raise MediaError(msg)
        parts: list[dict[str, object]] = [{"text": question.replace(BOX, NAMED_BOX)}]
        for path in images[:MAX_IMAGES]:
            data = _inline(path).split(",", 1)[1]
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": data}})
        how: dict[str, object] = {"temperature": 0.1}
        if self._model == MODEL:
            how["thinkingConfig"] = {"thinkingLevel": "low"}  # over a minute a photo without it
        if "JSON only" in question:
            how["responseMimeType"] = "application/json"
        body = {"contents": [{"parts": parts}], "generationConfig": how}
        headers = {"Content-Type": "application/json", "x-goog-api-key": key}
        url = f"{API}/{self._model}:generateContent"
        try:
            raw = self._post(url, headers, json.dumps(body).encode(), TIMEOUT)
        except MediaError as failure:
            raise MediaError(str(failure).replace(key, "[hidden]")) from None
        try:
            answer = dig(json.loads(raw), "candidates", 0, "content", "parts", 0, "text")
        except json.JSONDecodeError:
            msg = "Gemini answered with something other than JSON"
            raise MediaError(msg) from None
        if not isinstance(answer, str) or not answer.strip():
            msg = "Gemini gave no answer"
            raise MediaError(msg)
        return answer.strip()

    def describe_video(self, video: Path, question: str) -> str:
        with tempfile.TemporaryDirectory(prefix=".frames-", ignore_cleanup_errors=True) as folder:
            frames = sample_frames(video, Path(folder), FRAMES)
            return self.describe(frames, f"These are frames from one video, in order. {question}")


class FallbackVision:
    """The first vision that answers; the last failure is raised if none does.

    One that failed where a later one managed is asked last for a while, so a provider that is
    down does not cost every photo a wait.
    """

    def __init__(
        self, *visions: Vision | None, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._visions = [v for v in visions if v is not None]
        self._clock = clock
        self._rests_until: dict[int, float] = {}

    def describe(self, images: tuple[Path, ...], question: str) -> str:
        return self._first(lambda v: v.describe(images, question))

    def describe_video(self, video: Path, question: str) -> str:
        return self._first(lambda v: v.describe_video(video, question))

    def _first(self, ask: Callable[[Vision], str]) -> str:
        failure: Exception = MediaError("no vision model is configured")
        failed: list[Vision] = []
        for vision in sorted(self._visions, key=self._resting):
            try:
                answer = ask(vision)
            except Exception as error:
                log.warning("vision %s failed, trying the next: %s", type(vision).__name__, error)
                failure = error
                failed.append(vision)
            else:
                until = self._clock() + REST_S
                self._rests_until.update({id(v): until for v in failed})
                return answer
        raise failure

    def _resting(self, vision: Vision) -> bool:
        return self._rests_until.get(id(vision), 0.0) > self._clock()

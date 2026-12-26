"""Picture and video understanding with Google Gemini, and a vision that falls back to it.

Used as the backup reader when NVIDIA's vision endpoint is down (seen 2026-12-23: a 503
"content safety screening is temporarily unavailable" for hours). Frames are sampled the
same way as for NVIDIA and sent as inline JPEGs. The key stays in the keyring.
"""

from __future__ import annotations

import json
import logging
import tempfile
from collections.abc import Callable
from pathlib import Path

from aos.adapters.media.hosted import call, dig
from aos.adapters.media.nvidia_vision import _inline, sample_frames
from aos.ports.media import MediaError, Vision

log = logging.getLogger(__name__)

API = "https://generativelanguage.googleapis.com/v1beta/models"
MODEL = "gemini-3.5-flash"
MAX_IMAGES = 6
TIMEOUT = 90.0
FRAMES = 6


class GeminiVision:
    """Implements Vision."""

    def __init__(self, key: Callable[[], str], model: str = MODEL) -> None:
        self._key = key
        self._model = model

    def describe(self, images: tuple[Path, ...], question: str) -> str:
        if not images:
            msg = "there is no picture to look at"
            raise MediaError(msg)
        key = self._key()
        if not key:
            msg = "no Gemini key is stored (gemini_api_key)"
            raise MediaError(msg)
        parts: list[dict[str, object]] = [{"text": question}]
        for path in images[:MAX_IMAGES]:
            data = _inline(path).split(",", 1)[1]
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": data}})
        body = {"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.1}}
        headers = {"Content-Type": "application/json", "x-goog-api-key": key}
        url = f"{API}/{self._model}:generateContent"
        try:
            raw = call(url, headers, json.dumps(body).encode(), TIMEOUT)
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
    """The first vision that answers; the last failure is raised if none does."""

    def __init__(self, *visions: Vision | None) -> None:
        self._visions = [v for v in visions if v is not None]

    def describe(self, images: tuple[Path, ...], question: str) -> str:
        return self._first(lambda v: v.describe(images, question))

    def describe_video(self, video: Path, question: str) -> str:
        return self._first(lambda v: v.describe_video(video, question))

    def _first(self, ask: Callable[[Vision], str]) -> str:
        failure: Exception = MediaError("no vision model is configured")
        for vision in self._visions:
            try:
                return ask(vision)
            except Exception as error:
                log.warning("vision %s failed, trying the next: %s", type(vision).__name__, error)
                failure = error
        raise failure

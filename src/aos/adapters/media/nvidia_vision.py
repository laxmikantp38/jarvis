"""Picture and video understanding with NVIDIA's Nemotron vision-language model.

Pictures go up as small inline JPEGs. A video is understood by sampling a few
frames with ffmpeg and sending them as pictures, since the endpoint takes
images. The model only reads; it paints nothing.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import tempfile
from collections.abc import Callable
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from aos.adapters.media.ffmpeg_tools import duration, run
from aos.adapters.media.hosted import call, dig
from aos.ports.media import MediaError

log = logging.getLogger(__name__)

URL = "https://integrate.api.nvidia.com/v1/chat/completions"
MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
MAX_IMAGES = 6
MAX_SIDE = 1024
MAX_TOKENS = 600
TIMEOUT = 120.0
FRAMES = 4

Post = Callable[[str, dict[str, str], bytes, float], bytes]


class NvidiaVision:
    """Implements Vision."""

    def __init__(
        self,
        key: Callable[[], str],
        model: str = MODEL,
        post: Post | None = None,
    ) -> None:
        self._key = key
        self._model = model
        self._post = post or _post

    def describe(self, images: tuple[Path, ...], question: str) -> str:
        if not images:
            msg = "there is no picture to look at"
            raise MediaError(msg)
        key = self._key()
        if not key:
            msg = "no NVIDIA key is stored; add nvidia_api_key on the AI Control Center"
            raise MediaError(msg)
        content: list[dict[str, object]] = [{"type": "text", "text": question}]
        content.extend(
            {"type": "image_url", "image_url": {"url": _inline(path)}}
            for path in images[:MAX_IMAGES]
        )
        body = {
            "model": self._model,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": MAX_TOKENS,
            "temperature": 0.2,
            # The model reasons before answering. Left on, it spends the whole token budget
            # thinking and returns an empty answer about two times in three (seen 2026-12-05).
            "chat_template_kwargs": {"enable_thinking": False},
        }
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        try:
            raw = self._post(URL, headers, json.dumps(body).encode(), TIMEOUT)
        except MediaError as failure:
            raise MediaError(str(failure).replace(key, "[hidden]")) from None
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            msg = "the vision model answered with something other than JSON"
            raise MediaError(msg) from None
        answer = dig(payload, "choices", 0, "message", "content")
        if not isinstance(answer, str) or not answer.strip():
            msg = "the vision model gave no answer"
            raise MediaError(msg)
        return answer.strip()

    def describe_video(self, video: Path, question: str) -> str:
        """A few evenly spaced frames, understood together."""
        with tempfile.TemporaryDirectory(prefix=".frames-", ignore_cleanup_errors=True) as folder:
            frames = sample_frames(video, Path(folder), FRAMES)
            return self.describe(frames, f"These are frames from one video, in order. {question}")


def sample_frames(video: Path, folder: Path, count: int) -> tuple[Path, ...]:
    """`count` JPEG frames spread evenly through the video, away from the very ends."""
    if not video.is_file():
        msg = f"there is no video at {video.name}"
        raise MediaError(msg)
    length = duration(video)
    frames: list[Path] = []
    for index in range(count):
        at = length * (index + 0.5) / count
        target = folder / f"frame{index}.jpg"
        run("-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(target))
        if target.is_file():
            frames.append(target)
    if not frames:
        msg = f"could not take frames from {video.name}"
        raise MediaError(msg)
    return tuple(frames)


def _inline(path: Path) -> str:
    """A picture as a data URL, shrunk so a request stays small."""
    try:
        with Image.open(path) as opened:
            image = opened.convert("RGB")
    except (OSError, UnidentifiedImageError):
        msg = f"{path.name} is not a picture the model can read"
        raise MediaError(msg) from None
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def _post(url: str, headers: dict[str, str], data: bytes, timeout: float) -> bytes:
    return call(url, headers, data, timeout)

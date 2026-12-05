"""NVIDIA Cosmos text-to-video, switched on only while a live check says it answers.

On the owner's key the endpoint returned 404 on 2026-11-29, so this adapter ships
dormant: `available` is False until a probe succeeds, and nothing in the product
claims AI footage while it is. The request is the documented one - model_mode,
prompt, resolution, num_frames, fps, seed - and the answer is a base64 MP4.
"""

from __future__ import annotations

import base64
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from aos.ports.media import MediaError, Rendered

log = logging.getLogger(__name__)

URL = "https://ai.api.nvidia.com/v1/cosmos/nvidia/cosmos3-nano"
STATUS_URL = "https://api.nvcf.nvidia.com/v2/nvcf/pexec/status/"
NAME = "nvidia:cosmos3-nano"
GENERATOR = "nvidia-cosmos"
FPS = 24
RESOLUTION = "720"
MAX_FRAMES = 121
POLL_SECONDS = 300
DEADLINE = 900.0
ACCEPTED = 202

type Exchange = Callable[
    [str, dict[str, str], bytes | None, float], tuple[int, dict[str, str], bytes]
]


class CosmosVideo:
    """Implements VideoGenerator."""

    def __init__(
        self,
        key: Callable[[], str],
        enabled: Callable[[], bool],
        exchange: Exchange | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._key = key
        self._enabled = enabled
        self._exchange = exchange or https_exchange
        self._sleep = sleep

    @property
    def name(self) -> str:
        return NAME

    @property
    def generator(self) -> str:
        return GENERATOR

    @property
    def available(self) -> bool:
        return bool(self._key()) and self._enabled()

    def animate(self, image: str, prompt: str, out: Path, seconds: int = 5) -> Rendered:
        """One clip from a text prompt; the still is not sent, the prompt carries the look."""
        if not self.available:
            msg = "Cosmos video is not available on this key"
            raise MediaError(msg)
        key = self._key()
        body = {
            "model_mode": "text2video",
            "prompt": prompt,
            "resolution": RESOLUTION,
            "num_frames": min(MAX_FRAMES, seconds * FPS + 1),
            "fps": FPS,
            "seed": 0,
        }
        headers = {
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "NVCF-POLL-SECONDS": str(POLL_SECONDS),
        }
        try:
            reply = self._await(headers, json.dumps(body).encode())
        except MediaError as failure:
            raise MediaError(str(failure).replace(key, "[hidden]")) from None
        encoded = reply.get("b64_video")
        if not isinstance(encoded, str) or not encoded:
            msg = "Cosmos answered without a video"
            raise MediaError(msg)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(encoded))
        return Rendered(out, NAME, "video/mp4", generator=GENERATOR)

    def _await(self, headers: dict[str, str], data: bytes) -> dict[str, object]:
        give_up = time.monotonic() + DEADLINE
        status, received, raw = self._exchange(URL, headers, data, POLL_SECONDS + 30.0)
        while status == ACCEPTED:
            request_id = received.get("nvcf-reqid", "")
            if not request_id or time.monotonic() > give_up:
                msg = "Cosmos did not finish in time"
                raise MediaError(msg)
            self._sleep(2.0)
            status, received, raw = self._exchange(
                STATUS_URL + request_id, headers, None, POLL_SECONDS + 30.0
            )
        if status != 200:  # noqa: PLR2004 - HTTP OK
            msg = f"Cosmos refused ({status}): {raw[:200].decode(errors='replace')}"
            raise MediaError(msg)
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            msg = "Cosmos answered with something other than JSON"
            raise MediaError(msg) from None
        return payload if isinstance(payload, dict) else {}


def https_exchange(
    url: str, headers: dict[str, str], data: bytes | None, timeout: float
) -> tuple[int, dict[str, str], bytes]:
    """(status, lower-cased headers, body) for one HTTPS request; HTTP errors are answers."""
    request = urllib.request.Request(url, data=data, headers=headers)  # noqa: S310 - https constants
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            received = {k.lower(): v for k, v in response.headers.items()}
            return int(response.status), received, response.read()
    except urllib.error.HTTPError as failure:
        return failure.code, {k.lower(): v for k, v in failure.headers.items()}, failure.read()
    except (urllib.error.URLError, TimeoutError) as failure:
        msg = f"could not reach NVIDIA: {failure}"
        raise MediaError(msg) from failure

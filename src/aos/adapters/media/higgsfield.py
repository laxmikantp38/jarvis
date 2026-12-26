"""Higgsfield Seedance 2.5 image-to-video: AI footage that costs money, priced before it is made.

Pay-as-you-go with no free credit, so nothing here runs unless he has approved the cost on
Telegram (see app/marketing/paid_video.py). The calls are the documented ones: a still is
uploaded in two steps (an upload URL, then a PUT), a clip is submitted, its status URL is polled
from every 2 s backing off to 10 s, and the finished MP4 is copied here at once, since Higgsfield
keeps outputs for only 7 days. `/estimate` prices a clip with the same body.

An empty balance answers 403: that is OutOfCredit, never retried and never topped up. A full
queue answers 429 with Retry-After, tried at most three times. failed, nsfw and canceled end a
clip without a video and cost nothing: ClipRefused, so the caller can stand a free clip in.
The key is sent only to api.higgsfield.ai - never to an upload or download URL - and is scrubbed
from every error.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from aos.adapters.media.higgsfield_prompts import prompts
from aos.domain.marketing.asset import HIGGSFIELD
from aos.ports.media import ClipRefused, MediaError, OutOfCredit, Rendered

log = logging.getLogger(__name__)

BASE = "https://api.higgsfield.ai"
HOST = "api.higgsfield.ai"
ENDPOINT = "bytedance/seedance-2.5/image-to-video"
NAME = "higgsfield:seedance-2.5"
RESOLUTION = "720p"
MIN_SECONDS, MAX_SECONDS = 4, 30
POLL_FIRST, POLL_MAX, POLL_GROWTH = 2.0, 10.0, 1.5
DEADLINE = 900.0
TRIES = 3
"""A 429 is tried at most this many times in all."""
WAIT_DEFAULT, WAIT_MOST = 10.0, 60.0
TIMEOUT = 60.0
DONE, ENDED = "completed", frozenset({"failed", "nsfw", "canceled", "cancelled"})
HTTP_OK, HTTP_FORBIDDEN, HTTP_BUSY = 200, 403, 429

type Exchange = Callable[
    [str, str, dict[str, str], bytes | None, float], tuple[int, dict[str, str], bytes]
]
"""(method, url, headers, body, timeout) -> (status, lower-cased headers, body)."""


class HiggsfieldVideo:
    """Implements PaidVideoGenerator."""

    def __init__(
        self,
        keys: Callable[[], tuple[str, str]],
        exchange: Exchange | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """`keys` returns (key id, key secret) from the keychain, or empty strings."""
        self._keys = keys
        self._exchange = exchange or https_exchange
        self._sleep = sleep
        self._clock = clock

    @property
    def name(self) -> str:
        return NAME

    @property
    def generator(self) -> str:
        return HIGGSFIELD

    @property
    def available(self) -> bool:
        key_id, secret = self._keys()
        return bool(key_id and secret)

    @property
    def key_hint(self) -> str:
        """Which key is stored, without revealing it: a new key clears 'out of credit'."""
        key_id, _ = self._keys()
        return hashlib.sha256(key_id.encode()).hexdigest()[:8] if key_id else ""

    def prompts(self, style: str) -> tuple[tuple[str, int], ...]:
        """(prompt, seconds) for each clip of a lookbook or a flat-lay."""
        return prompts(style)

    def estimate(self, image: str, prompt: str, seconds: int) -> float:
        body = self._body(self._public(image), prompt, seconds)
        reply = self._json("POST", f"{BASE}/estimate/{ENDPOINT}", body)
        try:
            return float(str(reply.get("usd", "")))
        except ValueError:
            msg = "Higgsfield gave no price for the clip"
            raise MediaError(msg) from None

    def animate(self, image: str, prompt: str, out: Path, seconds: int = 5) -> Rendered:
        if not self.available:
            msg = "Higgsfield is not set up: no key in the keychain"
            raise MediaError(msg)
        body = self._body(self._public(image), prompt, seconds)
        # The same clip asked twice (a lost answer, a restart) is the same request, billed once.
        once = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:32]
        submitted = self._json("POST", f"{BASE}/{ENDPOINT}", body, {"Idempotency-Key": once})
        status_url = str(submitted.get("status_url") or "")
        if not status_url:
            request_id = str(submitted.get("request_id") or "")
            status_url = f"{BASE}/requests/{request_id}/status" if request_id else ""
        if not status_url:
            msg = "Higgsfield accepted the clip but gave no way to follow it"
            raise MediaError(msg)
        video_url = self._await(status_url)
        status, _, raw = self._call("GET", video_url, None, {})
        if status != HTTP_OK or not raw:
            msg = f"the finished clip could not be downloaded ({status})"
            raise MediaError(msg)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(raw)
        return Rendered(out, NAME, "video/mp4", generator=HIGGSFIELD)

    # --- the calls -------------------------------------------------------------------------

    def _body(self, image_url: str, prompt: str, seconds: int) -> dict[str, object]:
        return {
            "image_url": image_url,
            "prompt": prompt,
            "duration": min(MAX_SECONDS, max(MIN_SECONDS, int(seconds))),
            "resolution": RESOLUTION,
            "generate_audio": False,
        }

    def _public(self, image: str) -> str:
        """A public https URL as it is; a local still uploaded first (uploading is free)."""
        if image.startswith("https://"):
            return image
        path = Path(image)
        if not path.is_file():
            msg = f"there is no still at {path.name}"
            raise MediaError(msg)
        kind = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        slot = self._json("POST", f"{BASE}/files/generate-upload-url", {"content_type": kind})
        upload, public = str(slot.get("upload_url") or ""), str(slot.get("public_url") or "")
        extra = slot.get("upload_headers")
        headers = {str(k): str(v) for k, v in extra.items()} if isinstance(extra, dict) else {}
        headers.setdefault("Content-Type", kind)
        if not upload or not public:
            msg = "Higgsfield gave no place to upload the still"
            raise MediaError(msg)
        status, _, _ = self._call("PUT", upload, path.read_bytes(), headers)
        if status not in {200, 201, 204}:
            msg = f"the still could not be uploaded ({status})"
            raise MediaError(msg)
        return public

    def _await(self, status_url: str) -> str:
        give_up = self._clock() + DEADLINE
        wait = POLL_FIRST
        while True:
            reply = self._json("GET", status_url, None)
            state = str(reply.get("status") or "").lower()
            if state == DONE:
                video = reply.get("video")
                url = video.get("url") if isinstance(video, dict) else None
                if not isinstance(url, str) or not url:
                    msg = "Higgsfield finished the clip but gave no video"
                    raise MediaError(msg)
                return url
            if state in ENDED:
                msg = f"Higgsfield ended the clip as {state}; nothing was billed"
                raise ClipRefused(msg)
            if self._clock() > give_up:
                msg = "Higgsfield did not finish the clip in time"
                raise MediaError(msg)
            self._sleep(wait)
            wait = min(POLL_MAX, wait * POLL_GROWTH)

    def _json(
        self,
        method: str,
        url: str,
        body: dict[str, object] | None,
        extra: dict[str, str] | None = None,
    ) -> dict[str, object]:
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(1, TRIES + 1):
            status, received, raw = self._call(method, url, data, extra or {})
            if status == HTTP_BUSY and attempt < TRIES:
                self._sleep(_retry_after(received))
                continue
            if status == HTTP_FORBIDDEN:  # an empty balance: stop, never retry, never top up
                msg = f"Higgsfield credit is used up: {self._said(raw)}"
                raise OutOfCredit(msg)
            if status != HTTP_OK:
                msg = f"Higgsfield refused ({status}): {self._said(raw)}"
                raise MediaError(msg)
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                msg = "Higgsfield answered with something other than JSON"
                raise MediaError(msg) from None
            return payload if isinstance(payload, dict) else {}
        msg = "Higgsfield's queue stayed full after three tries"
        raise MediaError(msg)

    def _call(
        self, method: str, url: str, data: bytes | None, extra: dict[str, str]
    ) -> tuple[int, dict[str, str], bytes]:
        headers = dict(extra)
        if urllib.parse.urlsplit(url).hostname == HOST:  # the key goes to Higgsfield only
            key_id, secret = self._keys()
            headers |= {
                "Authorization": f"Key {key_id}:{secret}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        try:
            return self._exchange(method, url, headers, data, TIMEOUT)
        except MediaError as failure:
            raise MediaError(self._scrub(str(failure))) from None

    def _said(self, raw: bytes) -> str:
        return self._scrub(raw[:200].decode(errors="replace"))

    def _scrub(self, text: str) -> str:
        for secret in self._keys():
            if secret:
                text = text.replace(secret, "[hidden]")
        return text


def _retry_after(headers: dict[str, str]) -> float:
    try:
        wait = float(headers.get("retry-after", ""))
    except ValueError:
        wait = WAIT_DEFAULT
    return min(max(wait, 1.0), WAIT_MOST)


def https_exchange(
    method: str, url: str, headers: dict[str, str], data: bytes | None, timeout: float
) -> tuple[int, dict[str, str], bytes]:
    """(status, lower-cased headers, body) for one HTTPS request; HTTP errors are answers."""
    if not url.startswith("https://"):
        msg = "only https addresses are called"
        raise MediaError(msg)
    request = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310 - https only
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            received = {k.lower(): v for k, v in response.headers.items()}
            return int(response.status), received, response.read()
    except urllib.error.HTTPError as failure:
        return failure.code, {k.lower(): v for k, v in failure.headers.items()}, failure.read()
    except (urllib.error.URLError, TimeoutError) as failure:
        msg = f"could not reach {urllib.parse.urlsplit(url).hostname}: {failure}"
        raise MediaError(msg) from failure

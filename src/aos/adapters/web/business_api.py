"""The store's read-only Business API over HTTP, and a fixture stand-in.

GET only, the six known endpoints only, the key only in the `x-bi-key` header. The key is read
at the moment of each call (so a rotated key needs no restart) and never goes into a message, a
log line or a file: every error here is written without it.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from aos.ports.business import (
    ENDPOINTS,
    BusinessApiError,
    NotConfigured,
    Refused,
    Unavailable,
)

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 25
MAX_BYTES = 8 * 1024 * 1024
Transport = Callable[[urllib.request.Request, float], tuple[int, bytes]]
"""(request, timeout) -> (status, body). Raises OSError when the server cannot be reached."""


def _urlopen(request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310 - https only
            return int(reply.status), bytes(reply.read(MAX_BYTES + 1))
    except urllib.error.HTTPError as failure:
        return int(failure.code), bytes(failure.read(MAX_BYTES + 1))


def _check(endpoint: str) -> None:
    if endpoint not in ENDPOINTS:
        raise BusinessApiError(f"{endpoint!r} is not a Business API endpoint Kabir may read")


class HttpBusinessApi:
    def __init__(
        self,
        base_url: str,
        key: Callable[[], str],
        transport: Transport = _urlopen,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._key = key
        self._transport = transport
        self._timeout = timeout

    def get(self, endpoint: str, params: Mapping[str, str] | None = None) -> dict[str, Any]:
        _check(endpoint)
        if not self._base.startswith("https://") and "localhost" not in self._base:
            raise BusinessApiError("the Business API must be reached over https")
        key = self._key().strip()
        if not key:
            raise NotConfigured(
                "no Business API key is stored on this machine (keychain: aos / bi_api_key_ghumr)"
            )
        query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v != ""})
        url = f"{self._base}/{endpoint}" + (f"?{query}" if query else "")
        request = urllib.request.Request(  # noqa: S310 - https checked above
            url, method="GET", headers={"x-bi-key": key, "accept": "application/json"}
        )
        try:
            status, body = self._transport(request, self._timeout)
        except (OSError, TimeoutError) as failure:
            raise Unavailable(f"the Business API could not be reached ({_why(failure)})") from None
        return _read(endpoint, status, body)


def _why(failure: BaseException) -> str:
    return type(failure).__name__


def _read(endpoint: str, status: int, body: bytes) -> dict[str, Any]:
    if status == 503:  # noqa: PLR2004
        raise NotConfigured("the server says the Business API is not configured yet (503)")
    if status in {401, 403}:
        raise Refused(f"the server refused this key or address ({status})")
    if status == 429:  # noqa: PLR2004
        raise Unavailable("the Business API is rate limiting this machine (429)")
    if status != 200:  # noqa: PLR2004
        raise Unavailable(f"the Business API answered {status} for {endpoint}")
    if len(body) > MAX_BYTES:
        raise Unavailable(f"the {endpoint} answer is larger than {MAX_BYTES} bytes")
    try:
        reply = json.loads(body.decode("utf-8"))
    except ValueError:
        raise Unavailable(f"the {endpoint} answer was not JSON") from None
    if not isinstance(reply, dict) or not reply.get("ok", False) or "data" not in reply:
        raise Unavailable(f"the {endpoint} answer was not in the expected shape")
    return reply


class FixtureBusinessApi:
    """Replies read from `<folder>/<endpoint>.json`: for tests and a dry run before the key exists."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def get(self, endpoint: str, params: Mapping[str, str] | None = None) -> dict[str, Any]:
        _check(endpoint)
        path = self._folder / f"{endpoint}.json"
        try:
            reply = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Unavailable(f"no fixture for {endpoint} in {self._folder}") from None
        if not isinstance(reply, dict) or "data" not in reply:
            raise Unavailable(f"fixture {path.name} is not a Business API reply")
        return reply

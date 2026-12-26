"""The one HTTP call every social adapter makes, with errors made readable.

Meta and Google both answer a failure with a JSON body that says what went
wrong; that sentence is what the person needs to see, so it becomes the
`MediaError` message. URLs are never logged here because Graph API calls carry
the access token in them.

A failure is a `GraphError`, which also keeps the HTTP status, Meta's error code and
whether the service was reached at all, so a caller can tell a refusal worth retrying
from one that never will mend.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from aos.ports.media import MediaError

TIMEOUT_SECONDS = 60
UPLOAD_TIMEOUT_SECONDS = 600

_PUBLIC_HOSTS = (
    "graph.facebook.com",
    "graph-video.facebook.com",
    "rupload.facebook.com",
    "graph.instagram.com",
)
_YOUTUBE_WRITES = ("/upload/youtube/", "/youtube/v3/")
_state = {"allowed": False}
_hold: list[Callable[[], str | None]] = []


def allow_public_writes(allowed: bool) -> None:
    """The one switch for anything that could publish: off unless a brand is in live mode.

    Called by the composition root from config (`publish_mode`). It starts off, so a process
    that never sets it can read from Meta and Google but can post nothing, whatever calls it.
    """
    _state["allowed"] = bool(allowed)


def hold_public_writes(refusal: Callable[[], str | None]) -> None:
    """A second switch, for a standby computer: why nothing may be posted from here now."""
    _hold[:] = [refusal]


def public_writes_allowed() -> bool:
    return _state["allowed"]


def _is_public_write(request: urllib.request.Request) -> bool:
    """A non-GET call to the Meta Graph API or to YouTube's data/upload API (not OAuth)."""
    if request.get_method() == "GET":
        return False
    parts = urllib.parse.urlsplit(request.full_url)
    host = (parts.hostname or "").lower()
    if host in _PUBLIC_HOSTS:
        return True
    return host in {"www.googleapis.com", "youtube.googleapis.com"} and any(
        parts.path.startswith(prefix) for prefix in _YOUTUBE_WRITES
    )


class GraphError(MediaError):
    """A failed API call: Meta's sentence, plus what a retry decision needs."""

    def __init__(
        self,
        message: str,
        *,
        status: int = 0,
        code: int = 0,
        subcode: int = 0,
        network: bool = False,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.subcode = subcode
        self.network = network
        """True when no answer came back: the request may or may not have arrived."""
        self.final = False
        """Set by the caller: the call was the one that makes a post public."""


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> dict[str, object]:
        if not self.body:
            return {}
        try:
            data = json.loads(self.body)
        except ValueError as failure:
            raise MediaError(f"unexpected non-JSON reply: {self.body[:200]!r}") from failure
        return data if isinstance(data, dict) else {"data": data}


def https_request(
    url: str,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    method: str = "GET",
) -> urllib.request.Request:
    """A Request that can only ever point at an https API."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise MediaError("refusing a non-https API call")
    return urllib.request.Request(  # noqa: S310 - https enforced just above
        url, data=data, headers=headers or {}, method=method
    )


def send(request: urllib.request.Request, timeout: float = TIMEOUT_SECONDS) -> Reply:
    if urllib.parse.urlsplit(request.full_url).scheme != "https":
        raise MediaError("refusing a non-https API call")
    if _hold and _is_public_write(request) and (held := _hold[0]()):
        raise MediaError(f"{held} No call was made.")
    if _is_public_write(request) and not _state["allowed"]:
        raise MediaError("test mode: nothing may be posted, commented or uploaded; "
                         "no call was made (set publish_mode = \"live\" in config to allow it)")
    try:
        with urllib.request.urlopen(  # noqa: S310 - https enforced just above
            request, timeout=timeout
        ) as response:
            headers = {key.lower(): value for key, value in response.headers.items()}
            return Reply(response.status, headers, response.read())
    except urllib.error.HTTPError as failure:
        body = failure.read()
        code, subcode = error_codes(body)
        raise GraphError(
            f"HTTP {failure.code}: {error_message(body)}",
            status=failure.code,
            code=code,
            subcode=subcode,
        ) from failure
    except (urllib.error.URLError, TimeoutError, OSError) as failure:
        reason = getattr(failure, "reason", None) or failure
        raise GraphError(f"could not reach the service: {reason}", network=True) from failure


def error_message(body: bytes) -> str:
    """The human sentence from a Graph or Google error body, else the raw start."""
    try:
        data = json.loads(body)
    except ValueError:
        return body[:300].decode("utf-8", errors="replace") or "no detail given"
    if not isinstance(data, dict):
        return str(data)[:300]
    error = data.get("error")
    if isinstance(error, dict):
        # Graph puts the friendlier text in error_user_msg when it has one.
        message = error.get("error_user_msg") or error.get("message") or error
        return str(message)
    if isinstance(error, str):
        return str(data.get("error_description") or error)
    return str(data)[:300]


def error_codes(body: bytes | dict[str, object]) -> tuple[int, int]:
    """Meta's (code, error_subcode) from an error body; (0, 0) when there are none."""
    data: object = body
    if isinstance(body, bytes):
        try:
            data = json.loads(body)
        except ValueError:
            return 0, 0
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict):
        return 0, 0
    return _int(error.get("code")), _int(error.get("error_subcode"))


def _int(value: object) -> int:
    try:
        return int(str(value))
    except ValueError:
        return 0

"""The one HTTP call every social adapter makes, with errors made readable.

Meta and Google both answer a failure with a JSON body that says what went
wrong; that sentence is what the person needs to see, so it becomes the
`MediaError` message. URLs are never logged here because Graph API calls carry
the access token in them.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from aos.ports.media import MediaError

TIMEOUT_SECONDS = 60
UPLOAD_TIMEOUT_SECONDS = 600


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
    try:
        with urllib.request.urlopen(  # noqa: S310 - https enforced just above
            request, timeout=timeout
        ) as response:
            headers = {key.lower(): value for key, value in response.headers.items()}
            return Reply(response.status, headers, response.read())
    except urllib.error.HTTPError as failure:
        raise MediaError(f"HTTP {failure.code}: {error_message(failure.read())}") from failure
    except (urllib.error.URLError, TimeoutError, OSError) as failure:
        reason = getattr(failure, "reason", None) or failure
        raise MediaError(f"could not reach the service: {reason}") from failure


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

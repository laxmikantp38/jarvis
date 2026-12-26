"""Authenticated Graph API calls for one Page, with the retry rules in one place.

Retried, with backoff (5 s, 30 s, 2 min): HTTP 429 and 5xx, a network failure, and Meta's
transient codes 1, 2, 4, 17, 32, 341 and 613. Never retried: code 190 (the token is dead)
or any permission error - those need him, not patience.

A call that makes something public (`final=True`) is retried only when Meta refused it
before doing anything (throttling). A network failure or a server error on such a call is
not retried, because the post may already be live; it is raised as "uncertain" and the
publication is checked against the platform later instead of being sent again.

When Meta reports its usage (`x-app-usage`, `x-business-use-case-usage`) at 95% or more,
the next call waits for the time Meta says, or fails at once if that is longer than the
retry budget.

Any code 190 is also reported to `on_token_error`, which marks the account unhealthy.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from aos.adapters.social import multipart
from aos.adapters.social.transport import (
    UPLOAD_TIMEOUT_SECONDS,
    GraphError,
    Reply,
    error_codes,
    https_request,
    send,
)

log = logging.getLogger(__name__)

DEFAULT_VERSION = "v26.0"
GRAPH_HOST = "https://graph.facebook.com"
VIDEO_HOST = "https://graph-video.facebook.com"
BACKOFF_SECONDS = (5.0, 30.0, 120.0)
THROTTLE_CODES = frozenset({4, 17, 32, 341, 613})
TRANSIENT_CODES = THROTTLE_CODES | {1, 2}
TOKEN_DEAD = 190
PERMISSION_CODES = frozenset({3, 10, *range(200, 300)})
USAGE_CEILING = 95
"""Percent of a Meta usage allowance at which the next call waits."""
HTTP_TOO_MANY = 429
HTTP_SERVER = 500
NOT_FOUND = 100


def retryable(failure: GraphError, *, final: bool) -> bool:
    if failure.code == TOKEN_DEAD or failure.code in PERMISSION_CODES:
        return False
    if failure.status in {401, 403}:
        return False
    throttled = failure.status == HTTP_TOO_MANY or failure.code in THROTTLE_CODES
    if final:
        return throttled
    return (
        throttled
        or failure.network
        or failure.status >= HTTP_SERVER
        or failure.code in TRANSIENT_CODES
    )


def uncertain(failure: GraphError) -> bool:
    """A failure on a publishing call after which the post may be live anyway."""
    return failure.final and (
        failure.network or failure.status >= HTTP_SERVER or failure.code in {1, 2}
    )


class MetaGraph:
    """Authenticated Graph API calls for one Page (and its Instagram account)."""

    def __init__(
        self, page_id: str, page_token: str, ig_user_id: str = "", version: str = DEFAULT_VERSION
    ) -> None:
        self.page_id = page_id
        self.ig_user_id = ig_user_id
        self.version = version
        self._token = page_token
        self.sleep: Callable[[float], None] = time.sleep
        self.clock: Callable[[], float] = time.monotonic
        self.on_token_error: Callable[[str], None] = lambda message: None
        self.backoff: tuple[float, ...] = BACKOFF_SECONDS
        self._wait_until = 0.0

    def get(self, node: str, params: dict[str, str]) -> dict[str, object]:
        def call() -> Reply:
            query = urllib.parse.urlencode({**params, "access_token": self._token})
            return send(https_request(f"{self._base()}/{node}?{query}", method="GET"))

        return self._json(node, call, final=False)

    def debug_self(self) -> dict[str, object]:
        """`debug_token` on this token, asked with the token itself. Read-only."""
        return self.get("debug_token", {"input_token": self._token})

    def post(self, node: str, params: dict[str, str], *, final: bool = False) -> dict[str, object]:
        def call() -> Reply:
            body = urllib.parse.urlencode({**params, "access_token": self._token}).encode()
            request = https_request(f"{self._base()}/{node}", data=body, method="POST")
            request.add_header("Content-Type", "application/x-www-form-urlencoded")
            return send(request)

        return self._json(node, call, final=final)

    def delete(self, node: str) -> None:
        def call() -> Reply:
            query = urllib.parse.urlencode({"access_token": self._token})
            return send(https_request(f"{self._base()}/{node}?{query}", method="DELETE"))

        self._json(node, call, final=False)

    def post_file(
        self,
        node: str,
        fields: dict[str, str],
        path: Path,
        host: str = GRAPH_HOST,
        *,
        final: bool = False,
    ) -> dict[str, object]:
        """A multipart POST with the file in the `source` field, as /photos and /videos want."""

        def call() -> Reply:
            body, content_type = multipart.encode(
                {**fields, "access_token": self._token}, "source", path
            )
            request = https_request(f"{self._base(host)}/{node}", data=body, method="POST")
            request.add_header("Content-Type", content_type)
            return send(request, UPLOAD_TIMEOUT_SECONDS)

        return self._json(node, call, final=final)

    def upload_bytes(self, url: str, path: Path) -> dict[str, object]:
        """Push raw video bytes to a resumable upload address (Instagram or Facebook reels)."""
        data = path.read_bytes()

        def call() -> Reply:
            request = https_request(url, data=data, method="POST")
            request.add_header("Authorization", f"OAuth {self._token}")
            request.add_header("offset", "0")
            request.add_header("file_size", str(len(data)))
            return send(request, UPLOAD_TIMEOUT_SECONDS)

        return self._json("upload", call, final=False)

    def wait_ready(self, container_id: str, limit_seconds: float, every: float) -> None:
        """Poll an Instagram container until it can be published."""
        deadline = self.clock() + limit_seconds
        while True:
            state = self.get(container_id, {"fields": "status_code,status"})
            code = str(state.get("status_code", ""))
            if code in {"FINISHED", "PUBLISHED"}:
                return
            if code in {"ERROR", "EXPIRED"}:
                raise GraphError(f"Instagram could not process it: {state.get('status', code)}")
            if self.clock() >= deadline:
                raise GraphError(f"Instagram still processing after {limit_seconds:.0f}s")
            self.sleep(every)

    def _json(self, node: str, call: Callable[[], Reply], *, final: bool) -> dict[str, object]:
        place = node.split("?", maxsplit=1)[0]
        pauses = list(self.backoff)
        while True:
            self._respect_usage()
            try:
                reply = call()
                self._note_usage(reply.headers)
                return _checked(reply.json(), place)
            except GraphError as failure:
                failure.final = final
                if failure.code == TOKEN_DEAD:
                    self._token_dead(str(failure))
                if not pauses or not retryable(failure, final=final):
                    raise
                pause = pauses.pop(0)
                log.info("Graph %s failed (%s); retrying in %.0fs", place, failure, pause)
                self.sleep(pause)

    def _token_dead(self, message: str) -> None:
        try:
            self.on_token_error(message)
        except Exception:  # the alert must never hide the failure itself
            log.warning("could not report a dead Meta token", exc_info=True)

    def _respect_usage(self) -> None:
        wait = self._wait_until - self.clock()
        if wait <= 0:
            return
        if wait > sum(self.backoff):
            raise GraphError(
                f"Meta's usage limit is reached; it allows calls again in {wait / 60:.0f} min",
                code=4,
            )
        self.sleep(wait)

    def _note_usage(self, headers: dict[str, str]) -> None:
        percent, regain_minutes = usage(headers)
        if percent >= USAGE_CEILING:
            pause = max(regain_minutes * 60.0, self.backoff[0] if self.backoff else 0.0)
            self._wait_until = self.clock() + pause
            log.warning("Meta usage at %d%%; pausing calls for %.0fs", percent, pause)

    def _base(self, host: str = GRAPH_HOST) -> str:
        return f"{host}/{self.version}"


def usage(headers: dict[str, str]) -> tuple[int, int]:
    """(highest usage percent, longest minutes until access regained) from Meta's headers."""
    highest, regain = 0, 0
    for name in ("x-app-usage", "x-business-use-case-usage", "x-page-usage"):
        raw = headers.get(name, "")
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        for entry in _usage_entries(data):
            for key in ("call_count", "total_time", "total_cputime"):
                highest = max(highest, _number(entry.get(key)))
            regain = max(regain, _number(entry.get("estimated_time_to_regain_access")))
    return highest, regain


def _usage_entries(data: object) -> list[dict[str, object]]:
    if isinstance(data, dict) and any(k in data for k in ("call_count", "total_time")):
        return [data]
    found: list[dict[str, object]] = []
    for value in data.values() if isinstance(data, dict) else []:
        for entry in value if isinstance(value, list) else []:
            if isinstance(entry, dict):
                found.append(entry)
    return found


def _number(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int | float):
        return int(value)
    return 0


def _checked(data: dict[str, object], node: str) -> dict[str, object]:
    # Graph occasionally answers 200 with an error body; treat it as the failure it is.
    error = data.get("error")
    if isinstance(error, dict):
        code, subcode = error_codes(data)
        message = str(error.get("error_user_msg") or error.get("message") or error)
        raise GraphError(message, code=code, subcode=subcode)
    if error:
        raise GraphError(f"Graph error on {node}: {error}")
    return data

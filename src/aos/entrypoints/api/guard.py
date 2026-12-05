"""Who may change things through the JSON API: only this interface itself, on loopback."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException
from fastapi import Request as HttpRequest

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

LOOPBACK = ("127.0.0.1", "localhost", "[::1]")


def same_origin(origin: str | None, referer: str | None, host: str | None, port: int) -> bool:
    """Both the Host header and the Origin (or Referer) must be this interface itself.

    Comparing Origin with Host alone would let a rebinding page, whose own name
    resolves to 127.0.0.1, pass; only loopback names on our port are accepted.
    """
    source = origin if origin else referer
    if not source or not host:
        return False
    allowed = {f"{name}:{port}" for name in LOOPBACK}
    return host.lower() in allowed and urllib.parse.urlparse(source).netloc.lower() in allowed


def local_only(runtime: Runtime) -> Callable[[HttpRequest], None]:
    """A route dependency: refuses a change that does not come from this interface (403)."""

    def check(http: HttpRequest) -> None:
        if not same_origin(
            http.headers.get("origin"),
            http.headers.get("referer"),
            http.headers.get("host"),
            runtime.settings.server.port,
        ):
            raise HTTPException(403, "Cross-site request refused.")

    return check


def local_host(runtime: Runtime) -> Callable[[HttpRequest], None]:
    """A route dependency for reads: the Host must be a loopback name on our port (403)."""

    def check(http: HttpRequest) -> None:
        host = (http.headers.get("host") or "").lower()
        if host not in {f"{name}:{runtime.settings.server.port}" for name in LOOPBACK}:
            raise HTTPException(403, "Only this interface may read the conversation.")

    return check


async def json_body(http: HttpRequest) -> dict[str, Any]:
    try:
        body = await http.json()
    except (json.JSONDecodeError, UnicodeDecodeError) as bad:
        raise HTTPException(400, "expected JSON") from bad
    return body if isinstance(body, dict) else {}


def text(body: dict[str, Any], name: str) -> str:
    """One field as text; a missing field or null is empty, never the word None."""
    value = body.get(name)
    return "" if value is None else str(value)

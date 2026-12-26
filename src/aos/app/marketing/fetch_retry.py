"""Retry a page fetch that failed for a passing reason, before QA calls it a problem.

A TLS hiccup, a timeout, a reset connection or a 5xx says nothing about the page; a 404 does.
Only the first kind is tried again (up to three tries, a short wait between), so a real missing
page still fails at once.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable

from aos.ports.web import WebError

TRIES = 3
BACKOFF = (0.6, 1.8)
"""Seconds to wait after the first and the second failed try."""
_HTTP = re.compile(r"HTTP (\d{3})")
_TRANSIENT_CODES = frozenset({408, 425, 429})


def transient(failure: Exception) -> bool:
    """True when trying again could work: not a definite HTTP 4xx answer."""
    found = _HTTP.search(str(failure))
    if found is None:
        return True  # SSL, timeout, reset, DNS: the network, not the page
    code = int(found.group(1))
    return code >= 500 or code in _TRANSIENT_CODES  # noqa: PLR2004 - 5xx is the server's


def with_retries[T](call: Callable[[], T], sleep: Callable[[float], None] = time.sleep) -> T:
    """`call()`, tried up to TRIES times while it fails with a WebError that may pass."""
    for attempt in range(TRIES):
        try:
            return call()
        except WebError as failure:
            if attempt == TRIES - 1 or not transient(failure):
                raise
            sleep(BACKOFF[min(attempt, len(BACKOFF) - 1)])
    raise AssertionError  # pragma: no cover - the loop returns or raises

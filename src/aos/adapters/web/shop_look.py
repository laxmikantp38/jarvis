"""One look at the shop's front page, for the watch (app/growth/shop_watch.py)."""

from __future__ import annotations

import httpx

TIMEOUT_S = 12.0
ANYWHERE = "https://www.gstatic.com/generate_204"
"""A page that is always there: tells a closed shop from a computer that is offline."""
BROKEN = 500


def look(host: str) -> str:
    try:
        answer = httpx.get(f"https://{host}/", timeout=TIMEOUT_S, follow_redirects=True)
    except httpx.HTTPError as failure:
        try:
            httpx.get(ANYWHERE, timeout=TIMEOUT_S)
        except httpx.HTTPError as offline:
            raise OSError("offline") from offline
        return f"no answer, {type(failure).__name__}"
    return f"error {answer.status_code}" if answer.status_code >= BROKEN else ""

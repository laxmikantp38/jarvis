"""Asking Telegram whether another copy is reading the bot, without taking any message.

A long poll with no offset: nothing is confirmed, so the messages are still there for whoever
reads next. A second reader makes Telegram answer 409. The address carries the bot token, so it
is never logged, and neither are errors that might quote it.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from aos.app.system.role import Answer, Probed

log = logging.getLogger(__name__)

API = "https://api.telegram.org"
CONFLICT = 409
MARGIN = 10.0
"""Seconds the connection may take beyond the poll itself."""


class TelegramProbe:
    def __init__(
        self,
        token: str,
        opener: Callable[..., Any] = urllib.request.urlopen,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._token = token
        self._open = opener
        self._clock = clock

    def __call__(self, wait: float) -> Probed:
        query = urllib.parse.urlencode({"timeout": int(wait), "limit": 1})
        began = self._clock()
        try:
            with self._open(
                f"{API}/bot{self._token}/getUpdates?{query}", timeout=wait + MARGIN
            ) as reply:
                updates = json.loads(reply.read())["result"]
        except urllib.error.HTTPError as failure:
            return self._refused(failure)
        except Exception as failure:  # no network, a broken answer
            log.debug("telegram probe: %s", type(failure).__name__)
            return Probed(Answer.OFFLINE)
        if updates:
            return Probed(Answer.PENDING, int(updates[0]["update_id"]))
        if self._clock() - began < wait - 1:
            return Probed(Answer.PENDING)
        return Probed(Answer.FREE)

    def _refused(self, failure: urllib.error.HTTPError) -> Probed:
        if failure.code == CONFLICT:
            try:
                body = failure.read().decode("utf-8", errors="replace")
            except Exception:
                body = ""
            if "webhook" not in body.lower():  # a webhook conflicts too, with no other copy
                return Probed(Answer.TAKEN)
        log.warning("telegram probe refused with HTTP %s", failure.code)
        return Probed(Answer.OFFLINE)

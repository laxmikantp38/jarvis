"""The Telegram bot, signing everything it sends with this computer's name.

It signs where every call of the library leaves for Telegram, so no message, card, file or voice
note can go out unsigned, whichever part of the service sends it.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from typing import Any

from telegram.ext import ExtBot
from telegram.request import BaseRequest, HTTPXRequest

from aos.common.assistant_name import signed

TEXTS = frozenset({"sendMessage", "editMessageText"})
CAPTIONS = frozenset(
    {
        "sendPhoto", "sendVideo", "sendDocument", "sendVoice", "sendAudio", "sendAnimation",
        "editMessageCaption",
    }
)  # fmt: skip
POOL = 256


class SignedBot(ExtBot[None]):
    def __init__(self, token: str, name: str, polling: BaseRequest | None = None) -> None:
        super().__init__(
            token, request=HTTPXRequest(connection_pool_size=POOL), get_updates_request=polling
        )
        with self._unfrozen():
            self._signature = name

    async def _post(self, endpoint: str, data: dict[str, Any] | None = None, **rest: Any) -> Any:
        field = "text" if endpoint in TEXTS else "caption" if endpoint in CAPTIONS else ""
        if field:
            data = dict(data or {})
            mode = str(data.get("parse_mode") or "").upper()
            name = html.escape(self._signature) if mode == "HTML" else self._signature
            data[field] = signed(name, str(data.get(field) or "")).rstrip()
        return await super()._post(endpoint, data, **rest)

    async def send_media_group(  # type: ignore[override]
        self, chat_id: int | str, media: Sequence[Any], **rest: Any
    ) -> Any:
        """An album has one caption, on its first picture."""
        name = str(rest.get("caption") or "")
        rest["caption"] = signed(self._signature, name).rstrip()
        return await super().send_media_group(chat_id, media, **rest)

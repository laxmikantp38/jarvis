"""One name per system, and that name in front of everything sent on Telegram."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from telegram import InputMediaPhoto
from telegram.request import BaseRequest, RequestData

from aos.adapters.channel.signed_bot import SignedBot
from aos.common import assistant_name as names
from aos.common.assistant_name import assistant_name, signed, unsigned
from aos.domain.team.introduction import introduces
from aos.domain.team.members import find, roster

FILE = """
[mac]
name = "Alfa"
meaning = "A Long Friendly Acronym"
[windows]
name = "Bravo"
"""


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv(names.ENV, raising=False)
    (tmp_path / names.FILE).write_text(FILE, encoding="utf-8")
    return tmp_path


def test_each_system_has_its_own_name_and_the_override_wins(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert assistant_name(root, "darwin") == "Alfa"
    assert assistant_name(root, "win32") == "Bravo"
    assert assistant_name(root, "linux") == names.NEUTRAL
    (root / ".env").write_text('AOS_AGENT_NAME=Old\nASSISTANT_NAME="Charlie"\n', encoding="utf-8")
    assert assistant_name(root, "darwin") == "Charlie"
    monkeypatch.setenv(names.ENV, "Delta")
    assert assistant_name(root, "win32") == "Delta"


def test_the_real_file_names_both_computers_differently() -> None:
    mac, windows = assistant_name(platform="darwin"), assistant_name(platform="win32")
    assert mac and windows
    if names.NEUTRAL not in {mac, windows} and not names._from_env_file(names.ROOT):
        assert mac != windows


def test_signed_once_and_a_quote_of_either_computer_loses_it(root: Path) -> None:
    text = signed("Bravo", "Kabir: the plan")
    assert text == "Bravo:- Kabir: the plan"
    assert signed("Bravo", text) == text
    assert unsigned("Bravo", text, root) == "Kabir: the plan"
    assert unsigned("Bravo", "Alfa:- Kabir: the plan", root) == "Kabir: the plan"
    assert unsigned("Bravo", "Kabir: Bravo:- no", root) == "Kabir: Bravo:- no"


def test_only_the_assistant_introduces_itself_by_it() -> None:
    members = roster("Bravo")
    chief, other = find(members, "chief"), find(members, "assistant")
    assert chief is not None and other is not None
    assert '"Main Bravo hu"' in introduces(chief)
    assert introduces(other) == ""


class Wire(BaseRequest):
    """Records what would have gone to Telegram."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []

    @property
    def read_timeout(self) -> float:
        return 1.0

    async def initialize(self) -> None: ...

    async def shutdown(self) -> None: ...

    async def do_request(  # noqa: PLR0913, PLR0917 - the library's signature
        self,
        url: str,
        method: str,
        request_data: RequestData | None = None,
        read_timeout: Any = None,
        write_timeout: Any = None,
        connect_timeout: Any = None,
        pool_timeout: Any = None,
    ) -> tuple[int, bytes]:
        endpoint = url.rsplit("/", 1)[-1]
        self.sent.append((endpoint, dict(request_data.parameters) if request_data else {}))
        message = {"message_id": 1, "date": 1, "chat": {"id": 42, "type": "private"}}
        result: Any = [message] if endpoint == "sendMediaGroup" else message
        return 200, json.dumps({"ok": True, "result": result}).encode()


def test_nothing_leaves_the_bot_without_the_name() -> None:
    wire = Wire()
    bot = SignedBot("1:x", "Bravo")
    bot._request = (bot._request[0], wire)  # type: ignore[misc]

    async def script() -> None:
        await bot.send_message(42, "hello")
        await bot.send_message(42, "<b>card</b>", parse_mode="HTML")
        await bot.edit_message_text("changed", chat_id=42, message_id=1)
        await bot.send_photo(42, b"x", caption="a reel")
        await bot.send_video(42, b"x")
        await bot.send_document(42, b"x", caption="a file")
        await bot.send_voice(42, b"x")
        await bot.send_media_group(42, [InputMediaPhoto(b"x"), InputMediaPhoto(b"y")])

    asyncio.run(script())
    said = [p.get("text") or p.get("caption") or str(p.get("media")) for _e, p in wire.sent]
    assert said[:6] == [
        "Bravo:- hello",
        "Bravo:- <b>card</b>",
        "Bravo:- changed",
        "Bravo:- a reel",
        "Bravo:-",
        "Bravo:- a file",
    ]
    assert said[6] == "Bravo:-" and "Bravo:-" in said[7]

"""`telegram.send_file`: a screenshot or other file goes to his Telegram, only from allowed places.

Fakes only: no Telegram, no keychain.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aos.app.execution.catalogue import build_registry
from aos.app.notification.send_file_tool import MAX_BYTES, SEND_FILE, SendFile
from aos.app.team.evaluation import EVAL_BLOCKED
from aos.domain.execution.permission import Level
from aos.domain.team.members import ASSISTANT, CHIEF, roster
from aos.ports.channel import DeliveryResult
from tests.unit.test_telegram_account_messaging import FakeAccount, account_channel


class FakeBot:
    def __init__(self, *, delivered: bool = True) -> None:
        self.delivered = delivered
        self.sent: list[tuple[Path, str]] = []

    def send_file(self, path: Path, caption: str = "") -> DeliveryResult:
        self.sent.append((path, caption))
        if not self.delivered:
            return DeliveryResult("telegram", delivered=False, detail="bot is down")
        return DeliveryResult("telegram", delivered=True, detail="77")


def shot(folder: Path, name: str = "screenshot-1.png", size: int = 10) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(b"x" * size)
    return path


def test_it_goes_from_the_account_with_the_message_id(tmp_path: Path) -> None:
    bot = FakeBot()
    channel = account_channel(FakeAccount(), fallback=bot)
    tool = SendFile((channel.send_file,), (tmp_path.resolve(),))
    path = shot(tmp_path)
    result = tool.invoke({"path": str(path), "caption": "your screen"})
    assert result.ok and result.outputs["status"] == "done"
    assert result.outputs["message_id"] == "201" and not bot.sent


def test_when_the_account_fails_the_bot_sends_it(tmp_path: Path) -> None:
    bot = FakeBot()
    channel = account_channel(FakeAccount(fail=RuntimeError("account down")), fallback=bot)
    tool = SendFile((channel.send_file,), (tmp_path.resolve(),))
    path = shot(tmp_path)
    result = tool.invoke({"path": str(path), "caption": "your screen"})
    assert result.ok and result.outputs["message_id"] == "77"
    assert bot.sent == [(path.resolve(), "your screen")]


def test_senders_are_tried_in_order_and_a_failure_says_why(tmp_path: Path) -> None:
    down, up = FakeBot(delivered=False), FakeBot()
    path = shot(tmp_path)
    sent = SendFile((down.send_file, up.send_file), (tmp_path.resolve(),)).invoke(
        {"path": str(path)}
    )
    assert sent.ok and len(down.sent) == len(up.sent) == 1
    failed = SendFile((down.send_file,), (tmp_path.resolve(),)).invoke({"path": str(path)})
    assert not failed.ok and failed.outputs == {"status": "failed", "reason": "bot is down"}
    none = SendFile((), (tmp_path.resolve(),)).invoke({"path": str(path)})
    assert not none.ok and "no Telegram channel" in none.outputs["reason"]


def test_a_file_outside_the_allowed_places_is_refused(tmp_path: Path) -> None:
    bot = FakeBot()
    tool = SendFile((bot.send_file,), ((tmp_path / "screens").resolve(),))
    outside = shot(tmp_path / "elsewhere", "notes.txt")
    result = tool.invoke({"path": str(outside)})
    assert (
        not result.ok
        and result.stage == "confinement"
        and "not in an allowed place" in (result.error or "")
    )
    sneaky = tool.invoke({"path": str(tmp_path / "screens" / ".." / "elsewhere" / "notes.txt")})
    assert not sneaky.ok and sneaky.stage == "confinement"
    relative = tool.invoke({"path": "notes.txt"})
    assert not relative.ok and relative.stage == "inputs"
    assert not bot.sent


@pytest.mark.parametrize(
    "name", [".env", ".env.local", "aos.db", "aos.db-wal", "keyring/secrets.json"]
)
def test_secrets_and_the_database_never_go_even_from_an_allowed_place(
    tmp_path: Path, name: str
) -> None:
    bot = FakeBot()
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("SECRET=1", encoding="utf-8")
    result = SendFile((bot.send_file,), (tmp_path.resolve(),)).invoke({"path": str(path)})
    assert not result.ok and result.stage == "confinement" and "never sent" in (result.error or "")
    assert not bot.sent


def test_over_50_mb_is_refused(tmp_path: Path) -> None:
    assert MAX_BYTES == 50 * 1024 * 1024
    bot = FakeBot()
    tool = SendFile((bot.send_file,), (tmp_path.resolve(),))
    big = tmp_path / "render.mp4"
    with big.open("wb") as handle:
        handle.truncate(MAX_BYTES + 1)
    result = tool.invoke({"path": str(big)})
    assert not result.ok and "over 50 MB" in (result.error or "") and not bot.sent
    with big.open("r+b") as handle:
        handle.truncate(MAX_BYTES)
    assert tool.invoke({"path": str(big)}).ok


def test_the_ceo_and_mona_hold_it_and_an_evaluation_never_sends() -> None:
    team = {m.key: m for m in roster("Chief")}
    assert team[CHIEF].holds(SEND_FILE) and team[ASSISTANT].holds(SEND_FILE)
    assert not any(team[k].holds(SEND_FILE) for k in ("engineer", "qa", "manager", "producer"))
    line = "take the screenshot with system.screenshot, then send it with telegram.send_file."
    assert line in team[CHIEF].brief and line in team[ASSISTANT].brief
    assert SEND_FILE in EVAL_BLOCKED
    spec = build_registry().get(SEND_FILE)
    assert spec.level is Level.OBSERVE and spec.inputs == ("path",)
    assert spec.optional == ("caption",)

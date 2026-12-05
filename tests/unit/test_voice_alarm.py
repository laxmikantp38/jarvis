"""Telegram voice alarms and voice-note transcription, on a fake bot. Nothing is sent anywhere."""

from __future__ import annotations

import asyncio
import threading
import time as wall
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.channel.telegram_channel import TelegramChannel
from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.app.scheduling.alarms import AlarmService
from aos.app.scheduling.scheduler import Scheduler
from aos.domain.notification.policy import NotificationPolicy
from aos.domain.scheduling.recurrence import EVERY_DAY, Recurrence
from aos.domain.scheduling.trigger import Channel, NotificationClass, Trigger
from aos.ports.channel import DeliveryResult, OutboundMessage
from aos.ports.notification import NotificationRequest

KOLKATA = ZoneInfo("Asia/Kolkata")


class FakeBot:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.voices: list[bytes] = []

    async def send_message(self, chat_id: str, text: str, reply_markup: object = None) -> None:
        self.texts.append(text)

    async def send_voice(self, chat_id: str, voice: Any) -> None:
        self.voices.append(voice.read())


def channel_with(bot: FakeBot, voice_note: Any = None) -> TelegramChannel:
    """A channel whose event loop runs on a thread, as in production, over a fake bot."""
    channel = TelegramChannel("fake-token", "42", voice_note=voice_note)
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    channel._loop = loop
    channel._application = SimpleNamespace(bot=bot)  # type: ignore[assignment]
    return channel


def alarm(**kwargs: object) -> OutboundMessage:
    defaults: dict[str, Any] = {
        "dedupe_key": "wake:1",
        "title": "Wake up",
        "body": "Time to get up.",
        "notification_class": NotificationClass.CRITICAL,
        "voice": True,
    }
    return OutboundMessage(**{**defaults, **kwargs})


def wait_for(condition: Any, seconds: float = 5.0) -> bool:
    deadline = wall.monotonic() + seconds
    while wall.monotonic() < deadline:
        if condition():
            return True
        wall.sleep(0.01)
    return bool(condition())


class TestVoiceAlarm:
    def test_the_text_goes_first_and_the_voice_note_follows(self, tmp_path: Path) -> None:
        bot, spoken = FakeBot(), []

        def note(text: str) -> Path:
            spoken.append(text)
            path = tmp_path / "n.ogg"
            path.write_bytes(b"OggS-audio")
            return path

        result = channel_with(bot, note).send(alarm())
        assert result == DeliveryResult("telegram", delivered=True, detail=None)
        assert bot.texts == ["Wake up" + chr(10) + "Time to get up."]
        assert wait_for(lambda: bot.voices == [b"OggS-audio"])
        assert spoken == ["Wake up. Time to get up."]

    def test_sending_does_not_wait_for_the_voice(self, tmp_path: Path) -> None:
        """The scheduler holds its lock while it sends; a slow voice must not stall it."""
        bot, release = FakeBot(), threading.Event()

        def slow(text: str) -> Path:
            release.wait(10)
            path = tmp_path / "slow.ogg"
            path.write_bytes(b"OggS")
            return path

        started = wall.monotonic()
        result = channel_with(bot, slow).send(alarm())
        assert result.delivered and wall.monotonic() - started < 1.0
        assert bot.texts and bot.voices == []
        release.set()
        assert wait_for(lambda: bot.voices == [b"OggS"])

    def test_if_the_voice_fails_the_text_alone_is_sent_and_the_failure_noted(self) -> None:
        bot = FakeBot()

        def broken(text: str) -> Path:
            raise RuntimeError("speech synthesis failed: UNAVAILABLE")

        channel = channel_with(bot, broken)
        assert channel.send(alarm()).delivered is True
        assert bot.texts and bot.voices == []
        noted = channel._send_voice(alarm())
        assert noted is not None and "voice failed" in noted and "UNAVAILABLE" in noted

    def test_without_a_speech_setup_the_text_is_still_sent(self) -> None:
        bot = FakeBot()
        channel = channel_with(bot)
        assert channel.send(alarm()).delivered and bot.texts and bot.voices == []
        assert channel._send_voice(alarm()) == "text sent; voice is not set up"

    def test_an_ordinary_message_is_never_spoken(self, tmp_path: Path) -> None:
        bot = FakeBot()
        channel_with(bot, lambda text: pytest.fail("must not speak")).send(alarm(voice=False))
        assert bot.texts and bot.voices == []


class TestTheAlarmChannel:
    def test_telegram_voice_is_a_channel_and_the_form_accepts_it(self) -> None:
        assert Channel("telegram-voice") is Channel.TELEGRAM_VOICE
        from aos.app.scheduling.alarms import parse_form

        form = parse_form(
            {"title": "Stand up", "channel": "telegram-voice", "schedule": "daily", "time": "07:00"}
        )
        assert form.channel is Channel.TELEGRAM_VOICE

    def test_a_firing_telegram_voice_alarm_asks_for_a_spoken_copy(self) -> None:
        sent: list[NotificationRequest] = []
        triggers = {
            key: Trigger(
                key=key,
                title="Morning",
                body="Time to get up.",
                recurrence=Recurrence(at=time(6, 0), days=EVERY_DAY),
                notification_class=NotificationClass.NORMAL,
                channel=channel,
            )
            for key, channel in (("voiced", Channel.TELEGRAM_VOICE), ("plain", Channel.TELEGRAM))
        }

        class Repo:
            def all(self) -> list[Trigger]:
                return list(triggers.values())

            def get(self, key: str) -> Trigger | None:
                return triggers.get(key)

            def save(self, trigger: Trigger) -> None:
                triggers[trigger.key] = trigger

        scheduler = Scheduler(Repo(), SimpleNamespace(submit=sent.append), KOLKATA)  # type: ignore[arg-type]
        before = datetime(2026, 8, 29, 18, 0, tzinfo=UTC)
        scheduler.prepare(before)
        assert scheduler.tick(before + timedelta(hours=6, minutes=40)) == 2
        assert {r.dedupe_key.split("@")[0]: r.voice for r in sent} == {
            "voiced": True,
            "plain": False,
        }

    def test_the_notifier_hands_the_voice_flag_to_the_channel(self) -> None:
        seen: list[OutboundMessage] = []

        class Wire:
            name = "telegram"
            reaches_a_real_person = False

            def send(self, message: OutboundMessage) -> DeliveryResult:
                seen.append(message)
                return DeliveryResult("telegram", delivered=True)

            def start(self, on_message: object) -> None: ...

            def stop(self) -> None: ...

        now = datetime(2026, 8, 30, 12, 0, tzinfo=UTC)
        notifier = ChannelNotifier(
            [Wire()], NotificationPolicy(daily_budget=12), KOLKATA, lambda: now
        )
        notifier.submit(
            NotificationRequest(
                dedupe_key="k:1",
                title="t",
                body="b",
                notification_class=NotificationClass.CRITICAL,
                due_at=now,
                voice=True,
            )
        )
        assert [m.voice for m in seen] == [True]

    def test_the_service_lists_the_new_channel_in_its_refusal(self) -> None:
        from aos.app.scheduling.alarms import AlarmError, parse_form

        with pytest.raises(AlarmError, match="telegram-voice"):
            parse_form({"title": "x", "channel": "pigeon", "schedule": "daily", "time": "07:00"})
        assert AlarmService  # imported to keep the module's public surface honest


class TestVoiceNotesIn:
    def test_a_voice_note_is_downloaded_transcribed_and_removed(self, tmp_path: Path) -> None:
        heard: list[str] = []
        handled: list[str] = []
        replies: list[str] = []
        downloaded: list[Path] = []

        class Handle:
            async def download_to_drive(self, target: Path) -> None:
                target.write_bytes(b"ogg")
                downloaded.append(target)

        class Bot:
            async def get_file(self, file_id: str) -> Handle:
                return Handle()

        async def reply(text: str) -> None:
            replies.append(text)

        def transcribe(path: Path) -> str:
            heard.append(path.name)
            return "kal ka report dikhao"

        channel = TelegramChannel("fake-token", "42", transcribe=transcribe, inbox=tmp_path)
        channel._handler = lambda m: handled.append(m.text)
        update = SimpleNamespace(
            message=SimpleNamespace(
                message_id=9,
                chat_id=42,
                voice=SimpleNamespace(file_id="f"),
                audio=None,
                reply_text=reply,
            )
        )
        asyncio.run(channel._on_voice(update, SimpleNamespace(bot=Bot())))  # type: ignore[arg-type]
        assert heard == ["9.ogg"] and handled == ["kal ka report dikhao"]
        assert replies == ["Heard: kal ka report dikhao"]
        assert not downloaded[0].exists()

    def test_a_transcription_failure_is_said_not_raised(self, tmp_path: Path) -> None:
        replies: list[str] = []

        class Handle:
            async def download_to_drive(self, target: Path) -> None:
                target.write_bytes(b"ogg")

        class Bot:
            async def get_file(self, file_id: str) -> Handle:
                return Handle()

        async def reply(text: str) -> None:
            replies.append(text)

        def broken(path: Path) -> str:
            raise RuntimeError("parakeet: service down | whisper: service down")

        channel = TelegramChannel("fake-token", "42", transcribe=broken, inbox=tmp_path)
        channel._handler = lambda m: pytest.fail("nothing to hand on")
        update = SimpleNamespace(
            message=SimpleNamespace(
                message_id=1,
                chat_id=42,
                voice=SimpleNamespace(file_id="f"),
                audio=None,
                reply_text=reply,
            )
        )
        asyncio.run(channel._on_voice(update, SimpleNamespace(bot=Bot())))  # type: ignore[arg-type]
        assert replies and "could not read" in replies[0]
        assert list(tmp_path.iterdir()) == []


class TestVoiceNoteDownload:
    def update(self, replies: list[str], size: int | None = None) -> SimpleNamespace:
        async def reply(text: str) -> None:
            replies.append(text)

        return SimpleNamespace(
            message=SimpleNamespace(
                message_id=3,
                chat_id=42,
                voice=SimpleNamespace(file_id="f", file_size=size),
                audio=None,
                reply_text=reply,
            )
        )

    def test_a_failed_download_is_said_not_raised(self, tmp_path: Path) -> None:
        replies: list[str] = []

        class Bot:
            async def get_file(self, file_id: str) -> object:
                raise RuntimeError("telegram is down")

        channel = TelegramChannel("t", "42", transcribe=lambda p: "x", inbox=tmp_path)
        channel._handler = lambda m: pytest.fail("nothing to hand on")
        asyncio.run(channel._on_voice(self.update(replies), SimpleNamespace(bot=Bot())))  # type: ignore[arg-type]
        assert replies and "telegram is down" in replies[0]

    def test_an_oversized_note_is_refused_before_it_is_downloaded(self, tmp_path: Path) -> None:
        replies: list[str] = []

        class Bot:
            async def get_file(self, file_id: str) -> object:
                raise AssertionError("must not download")

        channel = TelegramChannel("t", "42", transcribe=lambda p: "x", inbox=tmp_path)
        channel._handler = lambda m: None
        update = self.update(replies, size=50 * 1024 * 1024)
        asyncio.run(channel._on_voice(update, SimpleNamespace(bot=Bot())))  # type: ignore[arg-type]
        assert replies and "too long" in replies[0]

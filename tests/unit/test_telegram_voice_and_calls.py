"""Voice-note and call reminders, on fakes only: no Telegram, no speech engine, no real call."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Callable, Iterator
from datetime import datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config

from aos.adapters.channel import telegram_caller
from aos.adapters.channel.telegram_caller import (
    API_HASH,
    API_ID,
    SESSION,
    TelegramCaller,
    caller_from,
)
from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.notification.voice_delivery import CallDesk, CallRules, VoiceCourier
from aos.adapters.system.settings import Settings, TelegramCallerSettings
from aos.app.scheduling.alarms import AlarmError, AlarmService
from aos.app.scheduling.routine_tools import Day, routine_tools
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import Waking
from aos.domain.events.entry import MODULES, TYPES
from aos.domain.notification.call_budget import CallBudget
from aos.domain.notification.policy import NotificationPolicy, TimeWindow
from aos.domain.notification.spoken import spoken_words
from aos.domain.scheduling.recurrence import EVERY_DAY, Recurrence
from aos.domain.scheduling.trigger import Delivery, NotificationClass, Trigger
from aos.entrypoints.cli.telegram_login import telegram_login
from aos.ports.caller import CallOutcome, CallResult
from aos.ports.channel import DeliveryResult, OutboundMessage
from aos.ports.notification import NotificationRequest
from tests.unit.test_alarms import Beeper, Clock, Triggers, local

KOLKATA = ZoneInfo("Asia/Kolkata")
ROOT = Path(__file__).resolve().parents[2]
NOON = local(2026, 12, 6, 12)
"""Outside quiet hours (23:00-07:00 in these tests)."""
NIGHT = local(2026, 12, 6, 23, 30)


# --- fakes ----------------------------------------------------------------------------------


class Wire:
    """A Telegram-like channel: texts and voice notes are recorded, nothing is sent."""

    name = "telegram"
    reaches_a_real_person = False

    def __init__(self, *, voice_ok: bool = True) -> None:
        self.texts: list[str] = []
        self.voices: list[tuple[Path, str]] = []
        self.voice_ok = voice_ok

    def send(self, message: OutboundMessage) -> DeliveryResult:
        self.texts.append(message.rendered())
        return DeliveryResult(self.name, delivered=True)

    def send_voice_note(self, note: Path, caption: str) -> DeliveryResult:
        if not self.voice_ok:
            return DeliveryResult(self.name, delivered=False, detail="upload refused")
        self.voices.append((note, caption))
        return DeliveryResult(self.name, delivered=True)

    def start(self, on_message: object) -> None: ...

    def stop(self) -> None: ...


class Speech:
    def __init__(self, tmp: Path, *, broken: bool = False) -> None:
        self.tmp, self.broken = tmp, broken
        self.said: list[tuple[str, str]] = []

    def __call__(self, words: str, speaker: str) -> Path:
        if self.broken:
            msg = "speech synthesis failed: UNAVAILABLE"
            raise RuntimeError(msg)
        self.said.append((words, speaker))
        note = self.tmp / f"note-{len(self.said)}.ogg"
        note.write_bytes(b"OggS")
        return note


class Log:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, kind: str, data: dict[str, Any]) -> None:
        self.events.append((kind, data))

    def outcomes(self, kind: str) -> list[str]:
        return [d["outcome"] for k, d in self.events if k == kind]


class FakeCaller:
    def __init__(self, *outcomes: CallOutcome) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[tuple[Path, int]] = []

    def call(self, audio: Path, *, ring_seconds: int) -> CallResult:
        self.calls.append((audio, ring_seconds))
        outcome = self.outcomes.pop(0) if self.outcomes else CallOutcome.ANSWERED
        reason = "network down" if outcome is CallOutcome.FAILED else ""
        return CallResult(outcome, reason)


class Later:
    def __init__(self) -> None:
        self.waiting: list[tuple[float, Callable[[], None]]] = []

    def __call__(self, seconds: float, work: Callable[[], None]) -> None:
        self.waiting.append((seconds, work))

    def run_all(self) -> None:
        pending, self.waiting = self.waiting, []
        for _, work in pending:
            work()


def now_run(work: Callable[[], object]) -> None:
    work()


def message(**kwargs: Any) -> OutboundMessage:
    base: dict[str, Any] = {
        "dedupe_key": "gym@1",
        "title": "Gym",
        "body": "Head out now to stay on schedule.",
        "notification_class": NotificationClass.IMPORTANT,
        "speaker": "assistant",
    }
    return OutboundMessage(**{**base, **kwargs})


def request(**kwargs: Any) -> NotificationRequest:
    base: dict[str, Any] = {
        "dedupe_key": "gym@1",
        "title": "Gym",
        "body": "Head out now.",
        "notification_class": NotificationClass.IMPORTANT,
        "due_at": NOON,
        "speaker": "assistant",
        "alarm": True,
    }
    return NotificationRequest(**{**base, **kwargs})


class Rig:
    """A notifier with the voice courier and the call desk, all synchronous."""

    def __init__(  # noqa: PLR0913 - each knob a test turns
        self,
        tmp: Path,
        caller: FakeCaller | None = None,
        *,
        at: datetime = NOON,
        off: bool = False,
        voice_messages: bool = True,
        rules: CallRules | None = None,
    ) -> None:
        self.clock = Clock(at)
        self.wire, self.speech, self.log, self.later = Wire(), Speech(tmp), Log(), Later()
        self.off = off
        self.courier = VoiceCourier(self.speech, self.log, now_run, enabled=voice_messages)
        self.desk = CallDesk(
            lambda: caller,
            self.courier,
            self.clock,
            rules,
            announce=self.log,
            later=self.later,
            run=now_run,
        )
        self.notifier = ChannelNotifier(
            [self.wire],
            NotificationPolicy(daily_budget=50, quiet_hours=TimeWindow(time(23), time(7))),
            KOLKATA,
            self.clock,
            switched_off=lambda r: self.off,
            voice=self.courier,
            calls=self.desk,
        )


# --- the words ------------------------------------------------------------------------------


def test_his_assistant_says_sir_and_the_chief_does_not() -> None:
    assert (
        spoken_words("Gym", "Head out now.", "assistant") == "Sir, a reminder: Gym. Head out now."
    )
    assert (
        spoken_words("Call the CA", "Call the CA", "assistant") == "Sir, a reminder: Call the CA."
    )
    assert spoken_words("Backup failed", "", "") == "Backup failed."
    assert spoken_words("Gym", "", "assistant", late=True).startswith("Sir, this was due earlier")


# --- part A: voice notes --------------------------------------------------------------------


def _scheduler_with(trigger: Trigger) -> tuple[Scheduler, list[NotificationRequest]]:
    sent: list[NotificationRequest] = []
    scheduler = Scheduler(Triggers([trigger]), SimpleNamespace(submit=sent.append), KOLKATA)  # type: ignore[arg-type]
    return scheduler, sent


def test_a_voice_alarm_fires_as_a_voice_request_in_her_voice() -> None:
    trigger = Trigger(
        key="ca",
        title="Call the CA",
        body="Call the CA",
        recurrence=Recurrence(at=time(17, 0), days=EVERY_DAY),
        notification_class=NotificationClass.IMPORTANT,
        deliver=Delivery.VOICE,
    )
    scheduler, sent = _scheduler_with(trigger)
    scheduler.prepare(local(2026, 12, 6, 9))
    assert scheduler.tick(local(2026, 12, 6, 17)) == 1
    assert [(r.deliver, r.speaker, r.voice) for r in sent] == [(Delivery.VOICE, "assistant", False)]


def test_the_voice_note_carries_the_text_as_its_caption(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.notifier.submit(request(deliver=Delivery.VOICE))
    assert rig.wire.texts == []
    [(note, caption)] = rig.wire.voices
    assert note.read_bytes() == b"OggS" and caption == "Gym\nHead out now."
    assert rig.speech.said == [("Sir, a reminder: Gym. Head out now.", "assistant")]
    assert rig.log.outcomes("notify.voice") == ["sent"]
    assert rig.notifier.tally.delivered == 1


def test_when_speech_fails_the_text_goes_instead(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.speech.broken = True
    rig.notifier.submit(request(deliver=Delivery.VOICE))
    assert rig.wire.voices == [] and rig.wire.texts == ["Gym\nHead out now."]
    [(kind, data)] = rig.log.events
    assert kind == "notify.voice" and data["outcome"] == "text instead"
    assert "UNAVAILABLE" in data["reason"]


def test_a_refused_upload_also_falls_back_to_text(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.wire.voice_ok = False
    rig.notifier.submit(request(deliver=Delivery.VOICE))
    assert rig.wire.texts == ["Gym\nHead out now."]
    assert rig.log.outcomes("notify.voice") == ["text instead"]


def test_with_voice_messages_off_a_voice_alarm_is_plain_text(tmp_path: Path) -> None:
    rig = Rig(tmp_path, voice_messages=False)
    rig.notifier.submit(request(deliver=Delivery.VOICE))
    assert rig.wire.texts == ["Gym\nHead out now."] and rig.wire.voices == []
    assert rig.speech.said == []


def test_a_text_alarm_is_never_spoken(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.notifier.submit(request())
    assert rig.wire.texts == ["Gym\nHead out now."] and rig.speech.said == []


def test_the_voice_note_runs_off_the_callers_thread(tmp_path: Path) -> None:
    """The scheduler holds its lock while it hands over; speaking must not stall it."""
    started = threading.Event()
    release = threading.Event()
    wire = Wire()

    def slow(words: str, speaker: str) -> Path:
        started.set()
        release.wait(5)
        note = tmp_path / "slow.ogg"
        note.write_bytes(b"OggS")
        return note

    courier = VoiceCourier(slow)
    assert courier.deliver(message(), [wire]) is True
    assert started.wait(5) and wire.voices == []
    release.set()
    for _ in range(500):
        if wire.voices:
            break
        threading.Event().wait(0.01)
    assert len(wire.voices) == 1


def test_the_bot_sends_a_voice_message_with_a_caption(tmp_path: Path) -> None:
    from aos.adapters.channel.telegram_channel import TelegramChannel

    sent: list[tuple[bytes, str]] = []

    class Bot:
        async def send_voice(self, chat_id: str, voice: Any, caption: str = "") -> None:
            sent.append((voice.read(), caption))

    channel = TelegramChannel("fake-token", "42")
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    channel._loop = loop
    channel._application = SimpleNamespace(bot=Bot())  # type: ignore[assignment]
    note = tmp_path / "n.ogg"
    note.write_bytes(b"OggS-audio")
    assert channel.send_voice_note(note, "Gym\nHead out").delivered
    assert sent == [(b"OggS-audio", "Gym\nHead out")]
    loop.call_soon_threadsafe(loop.stop)


# --- the deliver field: form, tools, storage -------------------------------------------------


def _service(now: datetime) -> AlarmService:
    return AlarmService(Triggers(), KOLKATA, Clock(now))


def test_the_alarm_form_takes_deliver_and_an_edit_keeps_it() -> None:
    service = _service(NOON)
    form = {"title": "Stand", "schedule": "daily", "time": "17:00"}
    made = service.create({**form, "deliver": "call"})
    assert made.deliver is Delivery.CALL and service.view(made)["deliver"] == "call"
    assert service.update(made.key, {**form, "time": "17:30"}).deliver is Delivery.CALL
    assert service.update(made.key, {**form, "deliver": "voice"}).deliver is Delivery.VOICE
    assert service.create(form).deliver is Delivery.TEXT
    with pytest.raises(AlarmError, match="text, voice"):
        service.create({**form, "deliver": "shout"})


def test_her_tools_set_and_change_how_a_reminder_is_said() -> None:
    service = _service(NOON)
    tools = {t.name: t for t in routine_tools(Day(service, KOLKATA, Clock(NOON)))}
    added = tools["routine.add"].invoke(
        {"title": "Call the CA", "time": "5 pm", "deliver": "voice"}
    )
    assert added.ok and "as a voice note" in added.outputs["item"]
    changed = tools["routine.change"].invoke({"item": "call the ca", "deliver": "call"})
    assert changed.ok and "by a call" in changed.outputs["item"]
    [only] = service.all()
    assert only.deliver is Delivery.CALL and only.recurrence.at == time(17, 0)
    wrong = tools["routine.change"].invoke({"item": "call the ca", "deliver": "shout"})
    assert not wrong.ok


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, Config]]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "0028")
    yield database, config


def test_migration_0029_adds_deliver_defaulting_to_text(database: tuple[Path, Config]) -> None:
    path, config = database
    db = sqlite3.connect(path)
    db.execute(
        "INSERT INTO trigger (key, title, body, at, days, notification_class, enabled)"
        " VALUES ('wake', 'Morning', 'Up', '06:00:00', '0,1,2,3,4,5,6', 'critical', 1)"
    )
    db.commit()
    db.close()
    command.upgrade(config, "0029")
    db = sqlite3.connect(path)
    assert db.execute("SELECT deliver FROM trigger WHERE key='wake'").fetchone() == ("text",)
    db.close()
    command.downgrade(config, "0028")
    db = sqlite3.connect(path)
    columns = [row[1] for row in db.execute("PRAGMA table_info(trigger)")]
    assert "deliver" not in columns
    assert db.execute("SELECT title FROM trigger WHERE key='wake'").fetchone() == ("Morning",)
    db.close()


def test_the_repository_keeps_deliver(tmp_path: Path) -> None:
    from aos.adapters.persistence.sqlite.engine import (
        create_sqlite_engine,
        session_factory,
    )
    from aos.adapters.persistence.sqlite.models import Base
    from aos.adapters.persistence.sqlite.trigger_repository import (
        SqliteTriggerRepository,
    )

    engine = create_sqlite_engine(tmp_path / "t.db")
    Base.metadata.create_all(engine)
    repo = SqliteTriggerRepository(session_factory(engine))
    repo.save(
        Trigger(
            key="ca",
            title="CA",
            body="CA",
            recurrence=Recurrence(at=time(17, 0), days=EVERY_DAY),
            deliver=Delivery.CALL,
        )
    )
    found = repo.get("ca")
    assert found is not None and found.deliver is Delivery.CALL


# --- part B: calls --------------------------------------------------------------------------


def test_an_answered_call_is_logged_and_sends_nothing_else(tmp_path: Path) -> None:
    caller = FakeCaller(CallOutcome.ANSWERED)
    rig = Rig(tmp_path, caller)
    rig.notifier.submit(request(deliver=Delivery.CALL))
    assert len(caller.calls) == 1 and caller.calls[0][1] == 30
    assert rig.log.outcomes("notify.call") == ["answered"]
    assert rig.wire.voices == [] and rig.wire.texts == [] and rig.later.waiting == []


@pytest.mark.parametrize("outcome", [CallOutcome.MISSED, CallOutcome.DECLINED])
def test_a_missed_call_sends_the_voice_note_and_tries_once_more(
    tmp_path: Path, outcome: CallOutcome
) -> None:
    caller = FakeCaller(outcome, CallOutcome.MISSED)
    rig = Rig(tmp_path, caller)
    rig.notifier.submit(request(deliver=Delivery.CALL))
    assert len(rig.wire.voices) == 1
    assert [seconds for seconds, _ in rig.later.waiting] == [300.0]
    rig.later.run_all()
    assert len(caller.calls) == 2
    assert rig.later.waiting == [] and len(rig.wire.voices) == 1  # then it stops
    assert rig.log.outcomes("notify.call") == [outcome.value, "missed"]
    assert rig.log.outcomes("notify.voice") == ["sent"]


def test_a_failed_call_becomes_the_voice_note_without_a_retry(tmp_path: Path) -> None:
    rig = Rig(tmp_path, FakeCaller(CallOutcome.FAILED))
    rig.notifier.submit(request(deliver=Delivery.CALL))
    assert len(rig.wire.voices) == 1 and rig.later.waiting == []
    [call] = [d for k, d in rig.log.events if k == "notify.call"]
    assert call["outcome"] == "failed" and call["reason"] == "network down"


def test_without_credentials_a_call_is_a_voice_note_and_said_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path, None)
    rig.notifier.submit(request(deliver=Delivery.CALL))
    rig.notifier.submit(request(deliver=Delivery.CALL, dedupe_key="gym@2"))
    assert len(rig.wire.voices) == 2
    assert [d["reason"] for k, d in rig.log.events if k == "notify.call"] == ["caller not set up"]


def test_the_seventh_call_in_an_hour_is_a_voice_note(tmp_path: Path) -> None:
    caller = FakeCaller()
    rig = Rig(tmp_path, caller)
    for n in range(7):
        rig.notifier.submit(request(deliver=Delivery.CALL, dedupe_key=f"r@{n}"))
    assert len(caller.calls) == 6 and len(rig.wire.voices) == 1
    refused = [d for k, d in rig.log.events if k == "notify.call" and d["outcome"] == "not placed"]
    assert len(refused) == 1 and "6 calls an hour" in refused[0]["reason"]


def test_the_daily_limit_counts_a_whole_day() -> None:
    budget = CallBudget(per_hour=6, per_day=3)
    start = NOON
    for hour in range(3):
        assert budget.refusal(start + timedelta(hours=hour)) == ""
        budget.spend(start + timedelta(hours=hour))
    assert "3 calls a day" in budget.refusal(start + timedelta(hours=5))
    assert budget.refusal(start + timedelta(hours=24, minutes=1)) == ""


def test_switched_off_a_call_is_held_and_comes_back_as_a_voice_note(tmp_path: Path) -> None:
    caller = FakeCaller()
    rig = Rig(tmp_path, caller, off=True)
    rig.notifier.submit(request(deliver=Delivery.CALL))
    assert caller.calls == [] and rig.wire.voices == [] and rig.notifier.held_while_off == 1
    rig.off = False
    assert rig.notifier.release_switched_off() == 1
    assert caller.calls == [] and len(rig.wire.voices) == 1


def test_in_quiet_hours_only_a_critical_reminder_rings(tmp_path: Path) -> None:
    caller = FakeCaller()
    rig = Rig(tmp_path, caller, at=NIGHT)
    rig.notifier.submit(request(deliver=Delivery.CALL))
    assert caller.calls == [] and rig.wire.voices == []
    rig.notifier.submit(
        request(
            deliver=Delivery.CALL,
            dedupe_key="wake@1",
            notification_class=NotificationClass.CRITICAL,
        )
    )
    assert len(caller.calls) == 1
    rig.clock.at = local(2026, 12, 7, 7, 1)
    assert rig.notifier.release_due() == 1
    assert len(caller.calls) == 1 and len(rig.wire.voices) == 1  # the held one: a voice note


def test_a_retry_that_falls_in_quiet_hours_is_not_placed(tmp_path: Path) -> None:
    caller = FakeCaller(CallOutcome.MISSED)
    rig = Rig(tmp_path, caller, at=local(2026, 12, 6, 22, 58))
    rig.notifier.submit(request(deliver=Delivery.CALL))
    rig.clock.at = local(2026, 12, 6, 23, 3)
    rig.later.run_all()
    assert len(caller.calls) == 1 and len(rig.wire.voices) == 1
    assert rig.log.outcomes("notify.call") == ["missed", "not placed"]


def test_a_late_call_is_only_a_voice_note(tmp_path: Path) -> None:
    caller = FakeCaller()
    rig = Rig(tmp_path, caller)
    rig.notifier.submit(request(deliver=Delivery.CALL, late=True))
    assert caller.calls == [] and len(rig.wire.voices) == 1
    assert rig.speech.said[0][0].startswith("Sir, this was due earlier")


def test_a_critical_wake_marked_call_rings_on_its_first_step() -> None:
    sent: list[NotificationRequest] = []
    clock = Clock(local(2026, 12, 7, 6))
    waking = Waking(notifier=SimpleNamespace(submit=sent.append), alarm=Beeper(), now=clock)  # type: ignore[arg-type]
    wake = Trigger(
        key="wake",
        title="Morning",
        body="Time to get up.",
        recurrence=Recurrence(at=time(6, 0), days=EVERY_DAY),
        notification_class=NotificationClass.CRITICAL,
        deliver=Delivery.CALL,
    )
    assert waking.begin(wake, clock())
    waking.tick()
    clock.at += timedelta(minutes=3)
    waking.tick()
    assert [(r.deliver, r.speaker) for r in sent] == [
        (Delivery.CALL, "assistant"),
        (Delivery.TEXT, "assistant"),
    ]


def test_the_activity_log_knows_the_new_events() -> None:
    assert {"notify.voice", "notify.call"} <= TYPES and "notify" in MODULES


# --- the caller adapter and its set-up ---------------------------------------------------------


class Secrets:
    def __init__(self, **values: str) -> None:
        self.values = values

    def get(self, name: str) -> str | None:
        return self.values.get(name)

    def set(self, name: str, value: str) -> None:
        self.values[name] = value


def test_the_caller_exists_only_when_switched_on_and_fully_set_up() -> None:
    full = Secrets(**{API_ID: "12345", API_HASH: "hash", SESSION: "session"})
    assert caller_from(full, "owner", enabled=True) is not None
    assert caller_from(full, "owner", enabled=False) is None
    assert caller_from(full, " ", enabled=True) is None
    assert (
        caller_from(Secrets(**{API_ID: "12345", API_HASH: "hash"}), "owner", enabled=True) is None
    )
    assert (
        caller_from(Secrets(**{API_ID: "x", API_HASH: "h", SESSION: "s"}), "o", enabled=True)
        is None
    )


def test_settings_default_to_no_calls_and_the_spec_limits() -> None:
    cfg = TelegramCallerSettings()  # the code defaults, not the live config.toml
    assert (
        cfg.enabled,
        cfg.max_per_hour,
        cfg.max_per_day,
        cfg.ring_seconds,
        cfg.retry_after_min,
    ) == (
        False,
        6,
        30,
        30,
        5,
    )
    assert Settings().telegram.voice_messages is True


class CallDeclinedError(Exception):
    pass


class FakeTg:
    """pyrogram and py-tgcalls as far as the caller uses them."""

    def __init__(self, play: Callable[[], Any]) -> None:
        self.play_with = play
        self.log: list[str] = []
        fake = self

        class Client:
            def __init__(self, name: str, **kwargs: Any) -> None:
                fake.log.append(f"client in_memory={kwargs.get('in_memory')}")

            async def start(self) -> None:
                fake.log.append("connect")

            async def stop(self) -> None:
                fake.log.append("disconnect")

            async def get_users(self, who: str) -> Any:
                fake.log.append(f"resolve {who}")
                return SimpleNamespace(id=777)

        class PyTgCalls:
            def __init__(self, client: Any) -> None: ...

            async def start(self) -> None: ...

            async def play(self, peer: int, stream: Any) -> None:
                fake.log.append(f"play {peer}")
                await fake.play_with()

            async def leave_call(self, peer: int) -> None:
                fake.log.append(f"hang up {peer}")

        self.modules = {
            "pyrogram": SimpleNamespace(Client=Client),
            "pytgcalls": SimpleNamespace(PyTgCalls=PyTgCalls),
            "pytgcalls.types": SimpleNamespace(MediaStream=lambda path: path),
        }

    def library(self, name: str) -> Any:
        return self.modules[name]


def _caller(fake: FakeTg) -> TelegramCaller:
    return TelegramCaller(
        1, "hash", "session", "@owner", library=fake.library, length=lambda p: 0.0
    )


def test_an_answered_call_plays_twice_and_hangs_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(telegram_caller, "PAUSE_SECONDS", 0.0)

    async def answered() -> None:
        return None

    fake = FakeTg(answered)
    result = _caller(fake).call(tmp_path / "a.ogg", ring_seconds=30)
    assert result == CallResult(CallOutcome.ANSWERED)
    assert fake.log == [
        "client in_memory=True",
        "connect",
        "resolve owner",
        "play 777",
        "play 777",
        "hang up 777",
        "disconnect",
    ]


def test_no_answer_in_the_ring_time_is_missed(tmp_path: Path) -> None:
    async def ringing() -> None:
        await asyncio.sleep(30)

    fake = FakeTg(ringing)
    caller = _caller(fake)
    result = asyncio.run(caller._call(tmp_path / "a.ogg", 0))  # type: ignore[arg-type]
    assert result.outcome is CallOutcome.MISSED
    assert fake.log[-2:] == ["hang up 777", "disconnect"]


def test_a_declined_call_and_a_broken_one(tmp_path: Path) -> None:
    async def declined() -> None:
        raise CallDeclinedError

    async def broken() -> None:
        msg = "flood wait"
        raise RuntimeError(msg)

    assert (
        _caller(FakeTg(declined)).call(tmp_path / "a", ring_seconds=30).outcome
        is CallOutcome.DECLINED
    )
    failed = _caller(FakeTg(broken)).call(tmp_path / "a", ring_seconds=30)
    assert failed.outcome is CallOutcome.FAILED and "flood wait" in failed.reason


def test_without_the_libraries_a_call_fails_with_a_reason(tmp_path: Path) -> None:
    def missing(name: str) -> Any:
        raise ImportError(name)

    caller = TelegramCaller(1, "h", "s", "owner", library=missing, length=lambda p: 0.0)
    result = caller.call(tmp_path / "a", ring_seconds=30)
    assert result.outcome is CallOutcome.FAILED and "pyrogram" in result.reason


class FakeLogin:
    def __init__(self, codes_ok: list[bool]) -> None:
        self.codes_ok = codes_ok
        self.needs_password = False
        self.closed = False
        self.phone = ""

    def send_code(self, phone: str) -> None:
        self.phone = phone

    def sign_in(self, code: str) -> bool:
        return self.codes_ok.pop(0)

    def password(self, secret: str) -> bool:
        return True

    def finish(self) -> str:
        return "SESSION-STRING"

    def close(self) -> None:
        self.closed = True


def _answers(*replies: str) -> Callable[[str], str]:
    queue = list(replies)
    return lambda prompt: queue.pop(0)


def test_login_asks_again_after_a_wrong_code_and_stores_the_session() -> None:
    store = Secrets()
    login = FakeLogin([False, True])
    code = telegram_login(
        store,
        ask=_answers("12345", "+910000000000", "11111", "22222"),
        hidden=_answers("the-hash"),
        make=lambda api_id, api_hash: login,  # type: ignore[arg-type,return-value]
    )
    assert code == 0 and login.phone == "+910000000000"
    assert store.values == {API_ID: "12345", API_HASH: "the-hash", SESSION: "SESSION-STRING"}


def test_three_wrong_codes_store_no_session() -> None:
    store = Secrets(**{API_ID: "12345", API_HASH: "h"})
    login = FakeLogin([False, False, False])
    code = telegram_login(
        store,
        ask=_answers("+910000000000", "1", "2", "3"),
        hidden=_answers(),
        make=lambda api_id, api_hash: login,  # type: ignore[arg-type,return-value]
    )
    assert code == 1 and login.closed and SESSION not in store.values

"""Approvals and important messages from the assistant's own Telegram account, and "call me".

Fakes only: no Telegram, no keychain, no real call.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import replace
from datetime import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.channel.telegram_account import AccountClient, AccountReply, NotSetUp
from aos.adapters.channel.telegram_account_channel import (
    TelegramAccountChannel,
    account_text,
)
from aos.adapters.channel.telegram_caller import API_HASH, API_ID, SESSION
from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.system.settings import Settings
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.intake.execution_commands import ExecutionCommands
from aos.app.notification.call_owner_tool import CALL_OWNER, TITLE, CallOwner, status_line
from aos.app.team.evaluation import EVAL_BLOCKED
from aos.domain.execution.approval import Outcome, Request
from aos.domain.execution.permission import Level
from aos.domain.notification.policy import NotificationPolicy, TimeWindow
from aos.domain.scheduling.trigger import Delivery, NotificationClass
from aos.domain.team.job import JobStatus
from aos.domain.team.members import ASSISTANT, CHIEF, roster
from aos.entrypoints.service.call_wiring import owner_ring
from aos.entrypoints.service.channel_wiring import channels_for
from aos.entrypoints.service.notify_wiring import TeamNotify
from aos.ports.caller import CallOutcome
from aos.ports.channel import ACCOUNT_CHANNEL, DeliveryResult, InboundMessage, OutboundMessage
from aos.ports.execution import ToolResult
from aos.ports.notification import NotificationRequest
from tests.unit.test_alarms import Clock
from tests.unit.test_conversational_chat import execution_with
from tests.unit.test_conversational_chat import request as approval_request
from tests.unit.test_durable_jobs import status, until
from tests.unit.test_intake import NOW
from tests.unit.test_intake import build as build_intake
from tests.unit.test_telegram_commands import APPROVAL, TestRequestChanges
from tests.unit.test_telegram_voice_and_calls import (
    KOLKATA,
    NIGHT,
    NOON,
    FakeCaller,
    Rig,
    Secrets,
    Wire,
)

FULL = {API_ID: "12345", API_HASH: "hash", SESSION: "session"}


# --- fakes ----------------------------------------------------------------------------------


class FakePyrogram:
    """kurigram as far as the account client uses it; history is newest first."""

    def __init__(self, history: list[Any] | None = None) -> None:
        self.log: list[Any] = []
        self.history = history or []
        self.sent = 500
        fake = self

        class Client:
            def __init__(self, name: str, **kwargs: Any) -> None:
                fake.log.append(("client", kwargs.get("in_memory"), kwargs.get("no_updates")))

            async def connect(self) -> None:
                fake.log.append("connect")

            async def disconnect(self) -> None:
                fake.log.append("disconnect")

            async def get_users(self, who: str) -> Any:
                fake.log.append(f"resolve {who}")
                return SimpleNamespace(id=777)

            async def send_message(self, peer: int, text: str, parse_mode: Any = None) -> Any:
                fake.log.append(("text", peer, text, parse_mode))
                fake.sent += 1
                return SimpleNamespace(id=fake.sent)

            async def send_voice(self, peer: int, path: str, **kwargs: Any) -> Any:
                fake.log.append(("voice", peer, path, kwargs.get("caption")))
                return SimpleNamespace(id=900)

            async def get_chat_history(self, peer: int, limit: int = 0) -> Iterator[Any]:  # type: ignore[misc]
                for message in fake.history[:limit]:
                    yield message

        self.modules = {
            "pyrogram": SimpleNamespace(Client=Client),
            "pyrogram.enums": SimpleNamespace(ParseMode=SimpleNamespace(DISABLED="plain")),
        }

    def library(self, name: str) -> Any:
        return self.modules[name]


class FakeAccount:
    def __init__(self, *, fail: BaseException | None = None) -> None:
        self.fail = fail
        self.texts: list[str] = []
        self.voices: list[tuple[Path, str]] = []
        self.replies: list[AccountReply] = []
        self.latest = 100
        self.next_id = 200
        self.closed = False

    def _sent(self) -> int:
        if self.fail is not None:
            raise self.fail
        self.next_id += 1
        return self.next_id

    def send_text(self, text: str) -> int:
        sent = self._sent()
        self.texts.append(text)
        return sent

    def send_voice(self, note: Path, caption: str = "") -> int:
        sent = self._sent()
        self.voices.append((note, caption))
        return sent

    def send_file(self, path: Path, caption: str = "") -> int:
        return self._sent()

    def read_new_replies(self, since: int) -> list[AccountReply]:
        return [r for r in self.replies if r.id > since]

    def latest_id(self) -> int:
        return self.latest

    def close(self) -> None:
        self.closed = True


class Ticks:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def account_channel(  # noqa: PLR0913 - each knob a test turns
    account: FakeAccount,
    *,
    fallback: Any = None,
    waiting: bool = False,
    marker: Path | None = None,
    clock: Ticks | None = None,
    started: list[Any] | None = None,
) -> TelegramAccountChannel:
    runs = started if started is not None else []
    return TelegramAccountChannel(
        account,
        fallback=fallback,
        waiting=lambda: waiting,
        marker=marker,
        clock=clock or Ticks(),
        run=runs.append,
    )


def message(**kwargs: Any) -> OutboundMessage:
    base: dict[str, Any] = {
        "dedupe_key": "k",
        "title": "",
        "body": "Kiara needs your OK: push the bazaar fix",
        "notification_class": NotificationClass.NORMAL,
    }
    return OutboundMessage(**{**base, **kwargs})


# --- the account client ----------------------------------------------------------------------


def test_the_client_connects_once_resolves_him_once_and_sends_plain_text() -> None:
    fake = FakePyrogram()
    client = AccountClient(Secrets(**FULL), "@owner", library=fake.library)
    try:
        assert client.send_text("one") == 501
        assert client.send_text("two") == 502
    finally:
        client.close()
    assert fake.log == [
        ("client", True, True),
        "connect",
        "resolve owner",
        ("text", 777, "Assistant:- one", "plain"),
        ("text", 777, "Assistant:- two", "plain"),
        "disconnect",
    ]


def test_the_client_reads_only_his_new_messages_oldest_first() -> None:
    history = [
        SimpleNamespace(id=14, outgoing=False, text="no ab12cd34", reply_to_message_id=None),
        SimpleNamespace(id=13, outgoing=True, text="our own message"),
        SimpleNamespace(id=12, outgoing=False, text=None, caption="yes ab12cd34"),
        SimpleNamespace(id=11, outgoing=False, text="", caption=None),
        SimpleNamespace(id=10, outgoing=False, text="already read"),
    ]
    client = AccountClient(Secrets(**FULL), "owner", library=FakePyrogram(history).library)
    try:
        replies = client.read_new_replies(10)
        newest = client.latest_id()
    finally:
        client.close()
    assert [(r.id, r.text) for r in replies] == [(12, "yes ab12cd34"), (14, "no ab12cd34")]
    assert newest == 14


def test_without_credentials_the_client_is_not_set_up_and_never_connects() -> None:
    fake = FakePyrogram()
    client = AccountClient(Secrets(**{API_ID: "1", API_HASH: "h"}), "owner", library=fake.library)
    try:
        assert client.ready is False
        with pytest.raises(NotSetUp):
            client.send_text("hello")
    finally:
        client.close()
    assert fake.log == []
    assert AccountClient(Secrets(**FULL), " ", library=fake.library).ready is False


# --- the channel: out ------------------------------------------------------------------------


def test_an_approval_from_the_account_says_how_to_answer_by_reply() -> None:
    text = account_text(message(approvals=("ab12cd34",)))
    assert text.startswith("Kiara needs your OK")
    assert text.endswith(
        "Reply yes ab12cd34 to approve, no ab12cd34 to decline, "
        "or changes ab12cd34: what to change."
    )
    assert account_text(message()) == "Kiara needs your OK: push the bazaar fix"
    long = account_text(message(body="x" * 5000, approvals=("ab12cd34",)))
    assert len(long) <= 4000 and long.endswith("what to change.")


def test_the_account_sends_and_a_failure_goes_through_the_bot(
    caplog: pytest.LogCaptureFixture,
) -> None:
    account, bot = FakeAccount(), Wire()
    channel = account_channel(account, fallback=bot)
    sent = channel.send(message(approvals=("ab12cd34",)))
    assert sent == DeliveryResult(ACCOUNT_CHANNEL, delivered=True)
    assert "Reply yes ab12cd34" in account.texts[0] and bot.texts == []

    broken = account_channel(FakeAccount(fail=RuntimeError("flood wait")), fallback=bot)
    with caplog.at_level(logging.WARNING):
        result = broken.send(message(approvals=("ab12cd34",)))
    assert result.channel == "telegram" and result.delivered
    assert bot.texts == ["Kiara needs your OK: push the bazaar fix"]
    assert "flood wait" in caplog.text


def test_not_set_up_is_said_once_and_a_voice_note_falls_back_too(
    caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    bot = Wire()
    channel = account_channel(FakeAccount(fail=NotSetUp("not set up")), fallback=bot)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            channel.send(message())
        voiced = channel.send_voice_note(tmp_path / "n.ogg", "caption")
    assert len(bot.texts) == 3 and bot.voices == [(tmp_path / "n.ogg", "caption")]
    assert voiced.delivered and caplog.text.count("not set up") == 1


# --- the channel: in -------------------------------------------------------------------------


def test_replies_are_read_only_while_an_approval_waits_or_a_reply_is_expected() -> None:
    ticks, started = Ticks(), []
    idle = account_channel(FakeAccount(), clock=ticks, started=started)
    idle.start(lambda m: None)
    assert started == [] and idle.wanted() is False  # nothing waits: nothing polls

    backlog = account_channel(FakeAccount(), waiting=True, clock=ticks, started=started)
    backlog.start(lambda m: None)
    backlog.wake()
    assert started == []  # old approvals waiting, but nothing asked from here lately: no polling

    idle.send(message())  # the account wrote: a reply is expected for ten minutes
    assert len(started) == 1 and idle.wanted() is True
    idle.wake()
    assert len(started) == 1  # one reader, however often it is woken
    ticks.now += 601
    assert idle.wanted() is False

    asked = account_channel(FakeAccount(), waiting=True, clock=ticks, started=started)
    asked.start(lambda m: None)
    asked.send(message(approvals=("ab12cd34",)))  # an approval asked from here: read for 2 h
    ticks.now += 3600
    assert asked.wanted() is True
    ticks.now += 3601
    assert asked.wanted() is False


def test_his_replies_go_to_the_intake_with_their_ids_and_what_they_answer(
    tmp_path: Path,
) -> None:
    marker = tmp_path / "last-read"
    account = FakeAccount()
    heard: list[InboundMessage] = []
    channel = account_channel(account, marker=marker)
    channel.start(heard.append)
    channel.send(message(approvals=("ab12cd34",)))  # message 201: reading starts after it
    account.replies = [
        AccountReply(150, "too old"),
        AccountReply(202, "yes ab12cd34", reply_to=201),
        AccountReply(203, "kya scene hai"),
    ]
    assert channel.poll_once() == 2
    assert [(m.channel, m.external_id, m.text) for m in heard] == [
        (ACCOUNT_CHANNEL, "202", "yes ab12cd34"),
        (ACCOUNT_CHANNEL, "203", "kya scene hai"),
    ]
    assert "Reply yes ab12cd34" in heard[0].reply_to_text and heard[1].reply_to_text == ""
    assert marker.read_text(encoding="utf-8") == "203"

    again = account_channel(account, marker=marker)  # after a restart: carries on from 203
    again.start(heard.append)
    account.replies.append(AccountReply(204, "no ab12cd34"))
    assert again.poll_once() == 1 and heard[-1].text == "no ab12cd34"


def test_the_first_read_ever_starts_from_now_not_from_old_history() -> None:
    account = FakeAccount()
    account.replies = [AccountReply(90, "an old chat line")]
    heard: list[InboundMessage] = []
    channel = account_channel(account)
    channel.start(heard.append)
    assert channel.poll_once() == 0 and heard == []
    account.replies.append(AccountReply(101, "yes ab12cd34"))
    assert channel.poll_once() == 1 and heard[0].text == "yes ab12cd34"


# --- who sends what --------------------------------------------------------------------------


def notifier_with(account_wire: Any, bot: Wire, at: Any = NOON) -> ChannelNotifier:
    return ChannelNotifier(
        [bot],
        NotificationPolicy(daily_budget=50, quiet_hours=TimeWindow(time(23), time(7))),
        KOLKATA,
        Clock(at),
        account=account_wire,
    )


def note(kind: NotificationClass, key: str = "n") -> NotificationRequest:
    return NotificationRequest(key, "Still waiting", "Kiara ... (id ab12cd34)", kind, NOON)


def test_important_messages_and_escalation_reminders_go_from_the_account() -> None:
    account, bot = FakeAccount(), Wire()
    notifier = notifier_with(account_channel(account, fallback=bot), bot)
    notifier.submit(note(NotificationClass.IMPORTANT, "a"))
    notifier.send_now(note(NotificationClass.IMPORTANT, "escalation:remind:1"))
    notifier.submit(note(NotificationClass.NORMAL, "b"))
    assert len(account.texts) == 2 and len(bot.texts) == 1


def test_with_the_bot_as_sender_nothing_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    from aos.adapters.system import keyring_secrets

    monkeypatch.setattr(keyring_secrets.KeyringSecretStore, "get", lambda self, name: "x")
    base: dict[str, Any] = {
        "environment": "live",
        "timezone": "Asia/Kolkata",
        "telegram": {"enabled": True, "chat_id": "1"},
        "telegram_caller": {"enabled": True, "call_target": "owner"},
    }
    names = [c.name for c in channels_for(Settings(**base))]
    assert names == [ACCOUNT_CHANNEL, "telegram", "console"]
    as_bot = {**base, "telegram": {"enabled": True, "chat_id": "1", "sender": "bot"}}
    assert [c.name for c in channels_for(Settings(**as_bot))] == ["telegram", "console"]
    no_caller = {**base, "telegram_caller": {"enabled": False, "call_target": "owner"}}
    assert [c.name for c in channels_for(Settings(**no_caller))] == ["telegram", "console"]
    assert Settings().telegram.sender == "account"


class Phone(Wire):
    reaches_a_real_person = True


def test_team_approvals_go_from_the_bot_so_they_carry_buttons() -> None:
    account, bot = FakeAccount(), Phone()
    console = SimpleNamespace(name="console", reaches_a_real_person=False, send=lambda m: None)
    notify = TeamNotify([account_channel(account, fallback=bot), bot, console])  # type: ignore[list-item]
    notify.approval("Kiara needs your OK: push it", ("ab12cd34",), ())
    notify("telegram", "Kiara: done", ())
    notify("voice", "Meera: plan saved", ())
    notify(ACCOUNT_CHANNEL, "Mona: your day", ())
    assert account.texts == ["Mona: your day"]  # only what came from the account itself
    assert "push it" in bot.texts[0]  # the approval, from the bot, where buttons show
    assert bot.texts[1:] == ["Kiara: done", "Meera: plan saved"]


def test_an_approval_the_account_cannot_send_arrives_as_the_bot_card() -> None:
    got: list[OutboundMessage] = []
    bot = SimpleNamespace(
        name="telegram",
        reaches_a_real_person=True,
        send=lambda m: got.append(m) or DeliveryResult("telegram", delivered=True),
    )
    broken = account_channel(FakeAccount(fail=RuntimeError("down")), fallback=bot)
    TeamNotify([broken, bot]).approval("needs your OK", ("ab12cd34",), ())  # type: ignore[list-item]
    assert [m.approvals for m in got] == [("ab12cd34",)]  # the buttons come with it


# --- approving by reply ----------------------------------------------------------------------


class Approvals:
    def __init__(self, *requests: Request) -> None:
        self.items = {r.id: r for r in requests}

    def save(self, request: Request) -> None:
        self.items[request.id] = request

    def get(self, request_id: str) -> Request | None:
        return self.items.get(request_id)

    def pending(self) -> list[Request]:
        return [r for r in self.items.values() if r.outcome is Outcome.PENDING]

    def by_fingerprint(self, fingerprint: str) -> list[Request]:
        return []

    def recent(self, limit: int) -> list[Request]:
        return []


def from_account(intake: Any, text: str) -> list[str]:
    lines: list[str] = []
    intake.handle(InboundMessage(ACCOUNT_CHANNEL, "9", "owner", text, NOW), lines.append)
    return lines


def intake_deciding(*requests: Request) -> tuple[Any, Approvals]:
    approvals = Approvals(*requests)
    executor = Executor(
        registry=build_registry(),
        tools={},
        approvals=approvals,  # type: ignore[arg-type]
        actions=SimpleNamespace(append=lambda a: None, recent=lambda n=50: []),  # type: ignore[arg-type]
        now=lambda: NOW,
    )
    execution = ExecutionCommands(executor=executor, zone=KOLKATA, now=lambda: NOW)
    return replace(build_intake()[0], execution=execution), approvals


def pending_request(ident: str = "ab12cd34") -> Request:
    return Request(ident, "shell.run", Level.APPROVAL, "run it", "echo hi", "", NOW, "fp")


def test_yes_with_the_id_approves_through_the_normal_path() -> None:
    intake, approvals = intake_deciding(pending_request())
    reply = from_account(intake, "yes ab12cd34")
    assert reply[-1].startswith("Approved: run it -> echo hi")
    decided = approvals.items["ab12cd34"]
    assert decided.outcome is Outcome.GRANTED and decided.decided_by is not None
    assert decided.decided_by.value == "telegram"  # chat rules, not the local interface's


def test_no_with_the_id_declines_and_an_unknown_id_is_said_plainly() -> None:
    intake, approvals = intake_deciding(pending_request())
    assert from_account(intake, "No ab12cd34")[-1].startswith("Refused")
    assert approvals.items["ab12cd34"].outcome is Outcome.REFUSED
    assert from_account(intake, "yes 1a2b3c4d")[-1] == "No approval 1a2b3c4d is waiting."


def test_a_bare_yes_on_the_account_approves_nothing_and_asks_for_the_id() -> None:
    execution = execution_with(approval_request(ident="ab12cd34"))
    intake = replace(build_intake()[0], execution=execution)
    for word in ("yes", "Yes!", "no"):
        reply = from_account(intake, word)
        assert reply[-1].startswith("Which one? Reply") and "ab12cd34" in reply[-1]
    assert "Reply no <id>" in from_account(intake, "no")[-1]
    assert execution.decided == []


def test_changes_with_a_note_in_one_reply_goes_back_to_the_employee() -> None:
    team, jobs, agent, intake, _ = TestRequestChanges()._world()
    try:
        job = team.assign("engineer", "write it")
        until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
        reply = from_account(intake, f"changes {APPROVAL}: Make It Shorter")
        assert "Sent back to" in reply[-1]
        until(lambda: status(jobs, job) is JobStatus.COMPLETED)
        assert agent.feedback == ["Make It Shorter"]
        assert from_account(intake, "changes 99999999: x")[-1] == "Nothing is waiting on that."
    finally:
        team.shutdown()


# --- call me ---------------------------------------------------------------------------------


def call_tool(
    rang: list[tuple[str, str]], scheduled: list[dict[str, str]], lives: list[bool] | None = None
) -> CallOwner:
    def ring(words: str, speaker: str, live: bool = False) -> tuple[bool, str]:
        rang.append((words, speaker))
        if lives is not None:
            lives.append(live)
        return True, "Ringing him now on Telegram."

    def schedule(item: dict[str, str]) -> ToolResult:
        scheduled.append(item)
        return ToolResult(ok=True, outputs={"status": "done"})

    return CallOwner(
        ring, schedule, lambda: status_line(ASSISTANT, 2), lambda: ASSISTANT, Clock(NOON), KOLKATA
    )


def test_call_me_rings_now_with_her_status_line_or_his_message() -> None:
    rang: list[tuple[str, str]] = []
    tool = call_tool(rang, [])
    assert tool.invoke({}).ok
    assert tool.invoke({"message": "Sir, your day: gym at six."}).outputs["said"]
    assert rang == [
        (
            "Sir, you asked me to call. 2 approvals are waiting on you; the details are in chat.",
            ASSISTANT,
        ),
        ("Sir, your day: gym at six.", ASSISTANT),
    ]
    assert status_line(CHIEF, 0).startswith("You asked me to call. All is in hand")


def test_call_me_later_is_a_one_off_routine_item_that_calls() -> None:
    scheduled: list[dict[str, str]] = []
    tool = call_tool([], scheduled)
    tool.invoke({"in_minutes": "10", "message": "Time to leave"})
    tool.invoke({"at": "6 pm"})
    assert scheduled[0] == {
        "title": TITLE,
        "time": "12:10",
        "date": "2026-12-06",
        "note": "Time to leave",
        "deliver": "call",
    }
    assert scheduled[1]["time"] == "6 pm" and scheduled[1]["deliver"] == "call"
    assert not tool.invoke({"in_minutes": "soon"}).ok


def test_call_me_rings_even_in_quiet_hours_but_not_when_switched_off(tmp_path: Path) -> None:
    caller = FakeCaller(CallOutcome.ANSWERED)
    rig = Rig(tmp_path, caller, at=NIGHT)
    went, said = owner_ring(rig.notifier, rig.clock)("Sir, all good.", ASSISTANT)
    assert went and said == "Ringing him now on Telegram." and len(caller.calls) == 1
    assert rig.speech.said[-1] == ("Sir, all good.", ASSISTANT)
    rig.off = True
    went, said = owner_ring(rig.notifier, rig.clock)("Sir, all good.", ASSISTANT)
    assert not went and said == "Not calling: switched off." and len(caller.calls) == 1


def test_call_me_without_the_caller_says_so_and_sends_a_voice_note(tmp_path: Path) -> None:
    rig = Rig(tmp_path, None)
    went, said = owner_ring(rig.notifier, rig.clock)("Sir, all good.", ASSISTANT)
    assert went and "caller not set up" in said and "voice note" in said
    assert len(rig.wire.voices) == 1


def test_the_seventh_call_me_in_an_hour_is_a_voice_note(tmp_path: Path) -> None:
    caller = FakeCaller()
    rig = Rig(tmp_path, caller)
    ring = owner_ring(rig.notifier, rig.clock)
    for _ in range(6):
        assert ring("hello", ASSISTANT)[1] == "Ringing him now on Telegram."
    assert "6 calls an hour" in ring("hello", ASSISTANT)[1]
    assert len(caller.calls) == 6 and len(rig.wire.voices) == 1


def test_the_ceo_and_mona_hold_call_me_and_an_evaluation_never_rings() -> None:
    team = {m.key: m for m in roster("Chief")}
    assert team[CHIEF].holds(CALL_OWNER) and team[ASSISTANT].holds(CALL_OWNER)
    assert not any(team[k].holds(CALL_OWNER) for k in ("engineer", "qa", "manager", "producer"))
    assert CALL_OWNER in EVAL_BLOCKED
    spec = build_registry().get(CALL_OWNER)
    assert spec.level is Level.OBSERVE and set(spec.optional) == {
        "message",
        "at",
        "date",
        "in_minutes",
        "live",
    }
    assert Delivery.CALL.value == "call"

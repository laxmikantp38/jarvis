"""Everyone on the team can ring the owner on Telegram, as themselves, and nobody can pester."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from aos.adapters.system.settings import Settings
from aos.app.notification.call_owner_tool import OWN_CALLS_A_DAY, CallOwner
from aos.domain.scheduling.trigger import Delivery, NotificationClass
from aos.entrypoints.service.call_wiring import first_names, owner_ring
from aos.ports.caller import CallOutcome, CallResult
from aos.ports.execution import ToolResult

NOON = datetime(2026, 12, 30, 6, 30, tzinfo=UTC)
NAMES = first_names(Settings())
URGENT = {"message": "The checkout is failing. May I roll back?", "he_asked": "no"}


class Phone:
    """The notifier as far as a call needs it."""

    def __init__(self, outcome: CallOutcome = CallOutcome.ANSWERED, blocked: str = "") -> None:
        self.outcome, self.blocked = outcome, blocked
        self.calls: list[Any] = []
        self.texts: list[Any] = []

    def blocked_now(self, request: Any) -> str:
        return "" if request.notification_class is NotificationClass.CRITICAL else self.blocked

    def on_a_call(self) -> bool:
        return False

    def call_refusal(self) -> str:
        return ""

    def talk_now(self, request: Any, words: str, start: Any, on_result: Any) -> bool:
        self.calls.append((request, start))
        on_result(CallResult(self.outcome, ""))
        return True

    def send_now(self, request: Any) -> None:
        self.texts.append(request)


def tool(phone: Phone, speaker: str, later: list[dict[str, str]] | None = None) -> Any:
    clock = SimpleNamespace(now=NOON)
    ring = owner_ring(phone, lambda: clock.now, lambda *who: who, NAMES)  # type: ignore[arg-type,return-value]

    def schedule(item: dict[str, str]) -> ToolResult:
        (later if later is not None else []).append(item)
        return ToolResult(ok=True)

    made = CallOwner(
        ring, schedule, lambda: "You asked me to call.", lambda: speaker, lambda: clock.now,
        ZoneInfo("Asia/Kolkata"), NAMES,
    )  # fmt: skip
    return SimpleNamespace(call=made.invoke, clock=clock)


def test_asked_to_call_each_member_rings_as_themselves() -> None:
    for key in ("assistant", "engineer", "qa", "manager", "producer", "growth"):
        phone = Phone(blocked="quiet hours")
        assert tool(phone, key).call({"he_asked": "yes"}).ok, "he asked: quiet hours do not matter"
        request, (member, opening) = phone.calls[0]
        assert (request.speaker, member) == (key, key)
        assert opening == f"{NAMES(key)} here. You asked me to call."
    phone = Phone()
    assert tool(phone, "chief").call({}).ok
    assert phone.calls[0][1] == (), "the assistant's own call is as before"


def test_an_unasked_call_needs_a_reason_and_waits_for_quiet_hours() -> None:
    phone = Phone()
    assert not tool(phone, "engineer").call({}).ok, "without a reason there is no call"
    assert not tool(phone, "engineer").call({**URGENT, "in_minutes": "5"}).ok
    assert tool(phone, "engineer").call(URGENT).ok
    assert phone.calls[0][1][1] == f"{NAMES('engineer')} here. {URGENT['message']}"
    night = Phone(blocked="quiet hours")
    told = tool(night, "engineer").call(URGENT)
    assert not told.ok
    assert "quiet hours" in told.error
    assert night.calls == []


def test_a_member_calls_unasked_only_a_few_times_a_day() -> None:
    phone = Phone()
    qa = tool(phone, "qa")
    assert [qa.call(URGENT).ok for _ in range(4)] == [True] * OWN_CALLS_A_DAY + [False, False]
    assert qa.call({"he_asked": "yes"}).ok, "he may still ask for one"
    qa.clock.now += timedelta(days=1)
    assert qa.call(URGENT).ok


def test_an_unasked_call_he_misses_leaves_word() -> None:
    phone = Phone(CallOutcome.MISSED)
    tool(phone, "producer").call(URGENT)
    word = phone.texts[0]
    assert word.title == f"{NAMES('producer')} tried to call you"
    assert (word.body, word.deliver) == (URGENT["message"], Delivery.TEXT)
    answered = Phone()
    tool(answered, "producer").call(URGENT)
    assert answered.texts == []


def test_a_later_call_says_who_it_is_from() -> None:
    later: list[dict[str, str]] = []
    assert tool(Phone(), "manager", later).call({"he_asked": "yes", "in_minutes": "10"}).ok
    assert later[0]["note"].startswith(f"{NAMES('manager')} asked me to call you.")
    assert later[0]["deliver"] == "call"

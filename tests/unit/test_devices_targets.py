"""Which computer a command is for, from chat and Telegram, and what is answered."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from aos.app.computer.commands import ComputerCommands
from aos.app.computer.control import Outcome
from aos.app.devices.book import HERE, plain
from aos.app.devices.targets import Named, find, split
from aos.ports.channel import InboundMessage
from tests.unit.devices_support import identity, peer_of
from tests.unit.test_computer_control import world

MAC = peer_of(identity(), "Studio", "mac")
OFFICE = replace(peer_of(identity(), "OFFICE-9"), name="Office PC", aliases=("work laptop",))
HOME = {"home pc", "desktop 1"}
PEERS = [MAC, OFFICE]


@pytest.mark.parametrize(
    ("said", "rest", "who"),
    [
        ("open chrome on my mac", "open chrome", MAC.id),
        ("Open Chrome on my Mac.", "Open Chrome", MAC.id),
        ("open chrome on the office pc please", "open chrome", OFFICE.id),
        ("pause on studio", "pause", MAC.id),
        ("on my mac, open chrome", "open chrome", MAC.id),
        ("on office pc open chrome", "open chrome", OFFICE.id),
        ("mac pe chrome kholo", "chrome kholo", MAC.id),
        ("mere mac par chrome kholo", "chrome kholo", MAC.id),
        ("chrome kholo office pc pe", "chrome kholo", OFFICE.id),
        ("chrome mac pe kholo", "chrome kholo", MAC.id),
        ("open chrome on my work laptop", "open chrome", OFFICE.id),
        ("open chrome on office-pc", "open chrome", OFFICE.id),
        ("open chrome on this computer", "open chrome", HERE),
        ("open chrome on my home pc", "open chrome", HERE),
        ("play songs on youtube on my mac", "play songs on youtube", MAC.id),
    ],
)
def test_a_named_computer_is_found(said: str, rest: str, who: str) -> None:
    assert split(said, HOME, PEERS) == Named(rest, who)


@pytest.mark.parametrize(
    "said",
    ["open chrome", "play songs in hindi", "play songs on youtube", "pause", "what is on today",
     "open notes on the meeting", "", "on", "pe", "mac"],
)  # fmt: skip
def test_no_computer_is_named(said: str) -> None:
    assert split(said, HOME, PEERS) is None


def test_an_unknown_or_shared_name_is_asked_about() -> None:
    named = split("open chrome on my gaming pc", HOME, PEERS)
    assert named is not None and not named.who and "I know: Studio, Office PC" in named.ask
    twins = [replace(MAC, aliases=("mac",)), replace(peer_of(identity(), "Air", "mac"))]
    assert find("my mac", HOME, twins)[0] == MAC.id  # his own word for one of them wins
    twins = [replace(MAC, name="A"), replace(peer_of(identity(), "B", "mac"))]
    assert find("my mac", HOME, twins) == ("", "Which one: A or B?")
    assert find("office pc", {"office pc"}, PEERS)[1] == "Which one: Office PC or this computer?"


def test_names_are_compared_plainly() -> None:
    assert plain("  My Office-PC. ") == "office pc" and plain("Mere Mac") == "mac"


class Others:
    """His other computers, as the chat path sees them."""

    def __init__(self, outcome: Outcome | None = None) -> None:
        self.asked: list[tuple[str, str, dict[str, str]]] = []
        self.outcome = outcome or Outcome("done", "desktop.open", "opened Chrome", 500)

    def named(self, text: str) -> Named | None:
        return split(text, HOME, PEERS)

    def here(self) -> str:
        return "Home PC"

    def act(self, who: str, tool: str, inputs: dict[str, str]) -> tuple[str, Outcome]:
        self.asked.append((who, tool, inputs))
        return "Studio", self.outcome


def said_to(tmp_path: Path, text: str, others: Others, channel: str = "telegram") -> Any:
    w = world(tmp_path)
    chat = ComputerCommands(w.control, "helper", others)
    now = datetime(2026, 12, 27, tzinfo=UTC)
    return chat.take(InboundMessage(channel, "1", "owner", text, now)), w


def test_a_command_for_another_computer_runs_only_there(tmp_path: Path) -> None:
    others = Others()
    reply, w = said_to(tmp_path, "Hey Helper, open chrome on my mac", others)
    assert reply == "Studio: opened Chrome (0.5 s)"
    assert others.asked == [(MAC.id, "desktop.open", {"app": "chrome"})]
    assert not w.tools["desktop.open"].calls
    others = Others()
    said_to(tmp_path, "close it on my mac", others)  # its own "it", over there
    assert others.asked == [(MAC.id, "desktop.window", {"app": "", "action": "close"})]


def test_the_answer_names_this_computer_on_telegram_only(tmp_path: Path) -> None:
    others = Others()
    reply, w = said_to(tmp_path, "open chrome", others)
    assert reply.startswith("Home PC: ok") and w.tools["desktop.open"].calls
    reply, _ = said_to(tmp_path, "open chrome on this pc", others, "local-ui")
    assert reply.startswith("ok (") and others.asked == []


def test_offline_failed_and_waiting_are_said_as_they_are(tmp_path: Path) -> None:
    for status, stage, evidence, reply in (
        ("failed", "offline", "Your Studio is offline (last seen 21:40)",
         "Your Studio is offline (last seen 21:40)."),
        ("failed", "not_found", "no such app", "Studio: Could not: no such app"),
        ("unverified", "", "no window yet", "Studio: Asked, not confirmed: no window yet (0.0 s)"),
        ("needs_approval", "", "needs your approval", "Studio: That needs your approval."),
    ):  # fmt: skip
        others = Others(Outcome(status, "desktop.open", evidence, 0, stage))
        assert said_to(tmp_path, "open chrome on my mac", others)[0] == reply


def test_it_asks_rather_than_guessing_and_leaves_songs_alone(tmp_path: Path) -> None:
    others = Others()
    reply, w = said_to(tmp_path, "open chrome on my tablet", others)
    assert "do not know a computer" in reply and not w.tools["desktop.open"].calls
    reply, w = said_to(tmp_path, "what is on my gaming pc", others)
    assert reply is None  # not a command: the team answers
    reply, w = said_to(tmp_path, "don't open chrome on my mac", others)
    assert reply is None and others.asked == []


def test_forwarded_words_never_reach_another_computer(tmp_path: Path) -> None:
    others = Others()
    w = world(tmp_path)
    chat = ComputerCommands(w.control, "", others)
    now = datetime(2026, 12, 27, tzinfo=UTC)
    message = InboundMessage("telegram", "1", "owner", "open chrome on my mac", now,
                             secondhand=True)  # fmt: skip
    assert chat.take(message) is None and others.asked == []

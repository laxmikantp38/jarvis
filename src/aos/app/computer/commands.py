"""Short computer commands typed or sent to Telegram, handled before the team model.

Only the owner's own words in his own chat: not a forwarded or quoted message, not a group,
not a member's thread, and not the answer to a question that is waiting.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from aos.app.computer.control import ComputerControl, Outcome
from aos.app.computer.parser import parse
from aos.app.computer.result import DONE, NEEDS_APPROVAL, UNVERIFIED
from aos.app.team.conversation import CHIEF, TEAM
from aos.ports.channel import ACCOUNT_CHANNEL, InboundMessage

OWN_CHATS = frozenset({"local-ui", "telegram", ACCOUNT_CHANNEL, "cli"})
AWAY = frozenset({"telegram", ACCOUNT_CHANNEL})
"""Where he may be away from every computer, so the answer names the one that did it."""
HERE = "here"
ELSEWHERE = frozenset({"not_found", "not_running"})


class Others(Protocol):
    """His other computers (`entrypoints/service/device_wiring.py`)."""

    def named(self, text: str) -> Any | None:
        """`rest`, `who`, `ask`, `mine` when the words name a computer."""
        ...

    def here(self) -> str: ...

    def act(self, who: str, tool: str, inputs: dict[str, str]) -> tuple[str, Outcome]: ...


@dataclass(frozen=True)
class ComputerCommands:
    control: ComputerControl
    name: str = ""
    """The assistant's configured name, which may lead the words."""
    others: Others | None = None

    def take(self, message: InboundMessage) -> str | None:
        """The evidence line to answer with; None when the words are not a command."""
        if message.channel not in OWN_CHATS or message.secondhand or message.reply_to_text:
            return None
        if message.member not in ("", CHIEF, TEAM):
            return None
        named = self.others.named(message.text) if self.others is not None else None
        if named is not None and named.who != HERE:
            return self._elsewhere(named, message.text)
        words = message.text if named is None else named.rest
        last = self.control.last()
        command = parse(words, playing=last is not None and last.kind == "media", name=self.name)
        if command is None:
            return None
        if command.inputs.get("app") == "" and last is None:
            return None  # "close it" with nothing to point at
        done = self.control.act(command.tool, command.inputs, message.channel)
        if command.or_team and done.stage in ELSEWHERE:
            return None
        away = message.channel in AWAY and self.others is not None
        return _line(done, self.others.here() if away and self.others else "")

    def _elsewhere(self, named: Any, said: str) -> str | None:
        """The command for the computer he named; asked back when it is not clear which."""
        command = parse(named.rest, playing=True, name=self.name)
        if command is None or self.others is None:
            return None
        if named.ask:
            # "play on my way" is a song; "open chrome on my tablet" is not
            if named.mine and parse(said, name=self.name) is not None:
                return None
            return str(named.ask)
        where, done = self.others.act(named.who, command.tool, command.inputs)
        return _line(done, where)


def _line(done: Outcome, where: str) -> str:
    seconds = f" ({done.took_ms / 1000:.1f} s)"
    if done.stage == "offline":
        return f"{done.evidence}."
    if done.status == DONE:
        said = done.evidence + seconds
    elif done.status == UNVERIFIED:
        said = f"Asked, not confirmed: {done.evidence}{seconds}"
    elif done.status == NEEDS_APPROVAL:
        said = f"That {done.evidence}."
    else:
        said = f"Could not: {done.evidence}"
    return f"{where}: {said}" if where else said

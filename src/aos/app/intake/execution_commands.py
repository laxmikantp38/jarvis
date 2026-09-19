"""Asking the agent to do something, and answering when it asks back.

Approvals arrive wherever he is, but the channel is carried through to the
decision rather than assumed, because L3 is refused from chat and that refusal
has to be based on where the message actually came from.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from aos.app.execution.executor import Executor, Pending
from aos.domain.execution.action import Action
from aos.domain.execution.approval import ApprovalError, Channel, Outcome
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import relaxation_warning

CHANNELS = {
    "telegram": Channel.TELEGRAM,
    "whatsapp": Channel.WHATSAPP,
    "cli": Channel.CLI,
    "local-ui": Channel.LOCAL_UI,
}


@dataclass(frozen=True, slots=True)
class ExecutionCommands:
    executor: Executor
    zone: ZoneInfo
    now: Callable[[], datetime]

    def tools(self, _: str = "") -> str:
        specs = self.executor.registry.all()
        return "What I can be asked to do:\n" + "\n".join(f"  {s.describe()}" for s in specs)

    def waiting(self, _: str = "") -> str:
        now = self.now()
        open_requests = [
            request
            for request in self.executor.approvals.pending()
            if request.status(now) is Outcome.PENDING
        ]
        if not open_requests:
            return "Nothing is waiting on you."

        lines = []
        for request in open_requests:
            left = int((request.expires_at - now).total_seconds() // 60)
            lines.append(f"{request.id}  {request.action} -> {request.target}  ({left}m left)")
        return "Waiting on you:\n" + "\n".join(f"  {line}" for line in lines)

    def approve(self, raw: str, channel: str = "cli") -> str:
        return self._decide(raw, granted=True, channel=channel)

    def deny(self, raw: str, channel: str = "cli") -> str:
        return self._decide(raw, granted=False, channel=channel)

    def history(self, _: str = "") -> str:
        actions = self.executor.actions.recent(15)
        if not actions:
            return "I have not done anything yet."
        lines = []
        for action in actions:
            when = action.finished_at.astimezone(self.zone).strftime("%d %b %H:%M")
            lines.append(f"{when}  {action.describe()}")
        return "What I did:\n" + "\n".join(f"  {line}" for line in lines)

    def why_did_you(self, raw: str) -> str:
        reference = raw.removeprefix("why did you").strip().strip("?")
        match = next((a for a in self.executor.actions.recent(100) if a.id == reference), None)
        if match is None:
            return "Which one? Use the id from 'history'."
        return f"{match.describe()}\n{match.why()}"

    def permission(self, raw: str) -> str:
        """`permission <tool> <level>` - and it says what it would mean."""
        parts = raw.split()
        if len(parts) < 3:  # noqa: PLR2004 - "permission", tool, level
            return "Say: permission <tool> <0|1|2|3>"
        _, name, level_text = parts[0], parts[1], parts[2]
        try:
            spec = self.executor.registry.get(name)
        except LookupError as unknown:
            return str(unknown)
        try:
            proposed = _level(level_text)
        except ValueError:
            return "A level is 0, 1, 2 or 3."

        warning = relaxation_warning(name, spec.level, proposed)
        if warning:
            return warning + "\nSet it from the local interface if you mean it."
        self.executor.registry.set_level(name, proposed)
        return f"{name} is now L{proposed.value}."

    def _decide(self, raw: str, *, granted: bool, channel: str) -> str:
        reference = raw.split(maxsplit=1)[-1].strip() if " " in raw else ""
        if not reference:
            return "Which one? Use the id from 'waiting'."
        try:
            decided = self.executor.decide(
                reference, granted=granted, via=CHANNELS.get(channel, Channel.TELEGRAM)
            )
        except ApprovalError as refusal:
            return str(refusal)
        verb = "Approved" if granted else "Refused"
        return f"{verb}: {decided.action} -> {decided.target}"


def run_reply(outcome: Action | Pending) -> str:
    """One shape for both answers, since "I need you" is an ordinary result."""
    return outcome.describe()


def _level(text: str) -> Level:
    return Level(int(text))

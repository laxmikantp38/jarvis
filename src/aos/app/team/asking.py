"""Asking the owner for an approval a job is parked on; a mixin of `Team`, split out."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from aos.app.agent.loop import Agent, Outcome
from aos.app.team.shared import Wiring
from aos.domain.team.job import Job
from aos.domain.team.members import Member

if TYPE_CHECKING:
    from aos.domain.execution.approval import Request

LONG_TARGET = 900
"""Past this many characters a target is sent as a file, to approve in the local app."""


class AsksHim:
    wiring: Wiring

    if TYPE_CHECKING:

        def _member(self, key: str) -> Member: ...

        def label(self, project: str) -> str: ...

        @staticmethod
        def _plain_ask(request: Request) -> str: ...

        @staticmethod
        def _long_ask(request: Request) -> str: ...

        @staticmethod
        def _whole_command(request: Request) -> str: ...

    def _ask_him(self, job: Job, agent: Agent, outcome: Outcome) -> None:
        name = self._member(job.member).name
        files: list[str] = []
        if self.wiring.preview is not None:
            for tool, inputs in agent.parked_calls():
                found = self.wiring.preview(tool, inputs)
                if found and Path(found).exists():
                    files.append(found)
        label = self.label(job.project)
        requests = [p.request for p in outcome.waiting]
        long = [r for r in requests if len(str(getattr(r, "target", ""))) > LONG_TARGET]
        asks = [self._plain_ask(r) for r in requests if r not in long]
        for request in long:  # too long to judge on a phone: the whole thing as a file, no button
            files.append(self._whole_command(request))
            asks.append(self._long_ask(request))
        text = f"{label}{name} needs your OK:\n" + "\n".join(asks)
        ids = tuple(r.id for r in requests if r not in long)  # only these earn answer buttons
        ask = getattr(self.wiring.notify, "approval", None)
        if ask is not None:
            ask(text, ids, tuple(files))
        else:
            self.wiring.notify("approval", text, tuple(files))

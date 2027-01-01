"""Sizing up a job before it runs; a mixin of `Team`, split out to keep it short.

The level (see `domain.team.complexity`) picks the path. A simple request tries the shared
`task:quick` list first and is promoted to level 2 if it is still working after a few steps;
a multi-step request is asked for a short plan first. An active `/model` override still
answers first, and with the setting off every job goes the same way as before.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from aos.app.agent.loop import Agent, Talk
from aos.app.team.shared import Wiring
from aos.domain.ai.registry import QUICK_LIST
from aos.domain.team.complexity import Level, level_of
from aos.domain.team.job import Job
from aos.domain.team.members import ASSISTANT, Member
from aos.ports.model import Completion

SEP = "\n\n"
PROMOTED = "promoted to level 2"
PLAN_NOTE = (
    "This is multi-step work. Before you act, write a short plan in your reply: the steps, "
    "who does each, and what done looks like. Then work through it; the plan itself needs no "
    "tool."
)


class QuickStart:
    """The quick list for the first `steps` model calls; then the full list for good."""

    def __init__(self, quick: Talk, full: Talk, steps: int, agent: Agent) -> None:
        self.full = full
        self._quick = quick
        self._steps = steps
        self._agent = agent
        self._calls = 0
        self.promoted = False

    def __call__(
        self, messages: list[dict[str, object]], system: str, tools: list[dict[str, object]]
    ) -> Completion:
        self._calls += 1
        if not self.promoted and self._calls > self._steps:  # still calling tools at its budget
            self.promoted = True
            self._agent.observe("promoted", PROMOTED)
        return (self.full if self.promoted else self._quick)(messages, system, tools)


def route(agent: Agent, level: Level, quick_steps: int) -> None:
    """Set the agent's models for one job of this level. A held agent is reset first."""
    base = agent.talk.full if isinstance(agent.talk, QuickStart) else agent.talk
    agent.talk = base
    preferring = getattr(base, "preferring", None)
    if level is Level.SIMPLE and callable(preferring):
        agent.talk = QuickStart(preferring(QUICK_LIST), base, quick_steps, agent)


def with_plan(text: str, level: Level, *, child: bool = False) -> str:
    """The request, with the plan paragraph for multi-step work a lead has not planned yet.

    A brief with numbered steps is a plan: asked for another, a small model wrote that and stopped.
    """
    if level is not Level.MULTI_STEP or child or ("\n1. " in text and "\n2. " in text):
        return text
    return f"{text}\n\n{PLAN_NOTE}"


class Routes:
    wiring: Wiring

    if TYPE_CHECKING:
        _lock: threading.RLock
        _chat_jobs: set[str]

        def job(self, job_id: str) -> Job | None: ...

        def _member(self, key: str) -> Member: ...

        def _project_context(self, project: str, brief: str) -> str: ...

        def _thread(self, job: Job) -> str: ...

        def _note(self, job: Job, kind: str, detail: str) -> None: ...

    def _routed(self, job: Job, agent: Agent) -> str:
        """The text the agent gets for this job, with its path set by the job's level."""
        if self.wiring.facts is not None:
            self.wiring.facts.brief(agent, job)
        text = self._framed(job)
        if not self.wiring.route_by_complexity:
            return text
        level = level_of(job.brief)
        route(agent, level, self.wiring.quick_steps)
        with self._lock:  # read and write together, so no other change is lost
            self._note(self.job(job.id) or job, "understood", understood(level))
        return with_plan(text, level, child=bool(job.parent))

    def route_eval(self, agent: Agent, prompt: str) -> str:
        """The same sizing for an evaluation case; the prompt the agent gets."""
        if not self.wiring.route_by_complexity:
            return prompt
        level = level_of(prompt)
        route(agent, level, self.wiring.quick_steps)
        return with_plan(prompt, level)

    def _framed(self, job: Job) -> str:
        text = job.brief
        if job.parent:
            parent = self.job(job.parent)
            boss = self._member(parent.member).name if parent else "the team"
            text = f"Assigned to you by {boss} (job {job.id}):\n{job.brief}"
        elif self.wiring.companion is not None and job.member == ASSISTANT:
            if job.id in self._chat_jobs:
                text = SEP.join(p for p in (text, self.wiring.companion.beside(text)) if p)
        parts = [self._project_context(job.project, job.brief), self._thread(job), text]
        return SEP.join(p for p in parts if p)


def understood(level: Level) -> str:
    return f"understood: level {int(level)} ({level.label})"

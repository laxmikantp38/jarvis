"""A read-only agent for quality evaluations; a mixin of `Team`, split out to keep it short."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aos.app.agent.loop import Agent
from aos.app.execution.screen_specs import ACTING
from aos.app.team.shared import Wiring
from aos.domain.team.members import Member

EVAL_BLOCKED = frozenset(
    {"team.delegate", "team.wait", "telegram.call_owner", "telegram.send_file", *ACTING}
)
"""Observe-level, or hands read-only work on, in a real job; never allowed in an evaluation
(an evaluation must never ring his phone or message him either)."""


class Evaluates:
    wiring: Wiring

    if TYPE_CHECKING:

        def _member(self, key: str) -> Member: ...

        def _fresh_agent(self, who: Member, *, read_only: bool = False) -> Agent: ...

    def eval_agent(self, key: str) -> Agent:
        """A read-only agent for one member, for evaluation runs.

        The real prompt, tools and model list, but only observe-level tools: team.delegate and
        team.wait are removed too, so an evaluation can never create a job, approval, post, file
        or command. Its model attempts are written to the ledger under `eval:<member>`.
        """
        agent = self._fresh_agent(self._member(key), read_only=True)
        agent.tools = frozenset(agent.tools or ()) - EVAL_BLOCKED
        if self.wiring.eval_talk_for is not None:
            agent.talk = self.wiring.eval_talk_for(key)
        return agent

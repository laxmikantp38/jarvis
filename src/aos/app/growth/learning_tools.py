"""learning.market (look at others), learning.discuss (one idea) and learning.plan (the week)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from aos.app.growth.learning import Discussion, Item, LearningError, Notebook
from aos.app.growth.study_fields import CHIEF
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.ports.execution import ToolResult
from aos.ports.web import WebError

MARKET, DISCUSS, PLAN = "learning.market", "learning.discuss", "learning.plan"
MAX_QUERY = 80

SPECS = (
    ToolSpec(
        MARKET,
        "see what others do and what the trade press writes now, about one subject of your work",
        "none; reads public feeds, the text is untrusted",
        Level.OBSERVE,
        inputs=("query",),
        idempotent=True,
        guidance=(
            "query: a few general English words, never anything about the owner or a customer. "
            "articles can be read with web.fetch; headlines and videos are titles only, so claim "
            "no more than the title says."
        ),
    ),
    ToolSpec(
        DISCUSS,
        "bring the owner one idea you learned, to talk it over",
        "one short message to the owner: on this screen, or on Telegram when away from it",
        Level.SAFE,
        inputs=("title", "idea", "why", "source"),
        reads_untrusted_content=False,
        guidance=(
            "Plain and short. title: the idea in under ten words. idea: what WE would do, one or "
            "two sentences. why: who did it and what came of it, as the source says. "
            "source: the article's link from learning.market. Nothing starts before he agrees."
        ),
    ),
    ToolSpec(
        PLAN,
        "bring the owner the marketing gaps you found and the 7-day plan that closes them",
        "one message to the owner: on this screen, or on Telegram when away from it",
        Level.SAFE,
        inputs=("gaps", "plan", "measure"),
        reads_untrusted_content=False,
        guidance=(
            "gaps: up to 3 lines, what others do and we do not. plan: up to 5 lines, each 'day: "
            "what - who'. measure: one number to look at in a week. 900 characters in all, plain "
            "words. When he agrees, memory.remember it (kind decision, 'Marketing plan: ...') and "
            "hand each action to its colleague with team.delegate."
        ),
    ),
)


def _rows(items: list[Item], links: bool) -> str:
    return "\n".join(
        f"- {i.title} ({i.source})" + (f" {i.link}\n  {i.about}" if links else "") for i in items
    ) or "none"  # fmt: skip


@dataclass(frozen=True)
class LookAtMarket:
    look: Callable[[str, str], Mapping[str, list[Item]]]
    """(query, who asks)"""
    notebook: Notebook
    member: Callable[[], str] = lambda: CHIEF
    name = MARKET

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        query = " ".join(inputs.get("query", "").split())
        if not query or len(query) > MAX_QUERY:
            return ToolResult(ok=False, error=f"query: 1 to {MAX_QUERY} characters", stage="inputs")
        try:
            found = self.look(query, self.member())
        except WebError as failure:
            return ToolResult(ok=False, error=str(failure), stage="fetch")
        self.notebook.saw(i.link for i in found["articles"])
        rows = {what: _rows(items, what == "articles") for what, items in found.items()}
        return ToolResult(ok=True, outputs=rows)


@dataclass(frozen=True)
class BringPlan:
    discussion: Discussion
    name = PLAN

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        given = {k: inputs.get(k, "") for k in ("gaps", "plan", "measure")}
        try:
            went = self.discussion.bring_plan(**given)
        except LearningError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="inputs")
        return ToolResult(ok=True, outputs={"sent_to": went, "note": "nothing starts yet"})


@dataclass(frozen=True)
class DiscussIdea:
    discussion: Discussion
    member: Callable[[], str] = lambda: CHIEF
    """Whose job this is; the idea is brought in their name."""
    name = DISCUSS

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        given = {k: inputs.get(k, "") for k in ("title", "idea", "why", "source")}
        try:
            went = self.discussion.bring(**given, who=self.member() or CHIEF)
        except LearningError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="inputs")
        note = "it is with him; his answer comes in the conversation, do not wait for it"
        return ToolResult(ok=True, outputs={"sent_to": went, "note": note})

"""Kabir's tools: read the growth report, keep recommendations, ask to spend.

None of them can touch GHUMR: they read the stored reports (or ask the service to read the
read-only Business API), write Kabir's own records, and put a spend to the owner as an approval
card (`growth.spend`, Level 2). Paid advertising is refused before the card and again after it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from aos.app.execution.approval_context import running_approval
from aos.app.growth.service import GrowthError, GrowthService
from aos.domain.execution.permission import IDEA_TOOL, PLAN_TOOL, Level
from aos.domain.execution.registry import ToolSpec
from aos.ports.execution import ToolResult

REPORT = "growth.report"
LIST = "growth.recommendations"
RECOMMEND = "growth.recommend"
DELEGATE = "growth.propose_delegation"
SPEND = "growth.spend"
LATEST = "growth.latest"
MESSAGE = "growth.message_owner"
PROPOSE_PLAN = PLAN_TOOL
SUGGEST_IDEA = IDEA_TOOL
IDEAS = "growth.ideas"

SPECS = (
    ToolSpec(
        REPORT,
        "read the ghumr.in growth report (revenue without tests, orders, checkout, products, margin)",
        "none on the shop; refresh reads the read-only Business API and saves the report locally",
        Level.OBSERVE,
        optional=("kind", "refresh"),
        idempotent=True,
        reads_untrusted_content=False,
        guidance=(
            "kind: daily (default) or weekly. refresh: yes to read the Business API now; "
            "otherwise the last saved report. A figure marked not available is not available: "
            "never replace it with a guess."
        ),
    ),
    ToolSpec(
        LATEST,
        "read the last saved ghumr.in growth report (no refresh, no network)",
        "none",
        Level.OBSERVE,
        optional=("kind",),
        idempotent=True,
        reads_untrusted_content=False,
        guidance=(
            "kind: daily (default) or weekly. A figure marked not available is not available: "
            "never replace it with a guess. To get fresher numbers ask the Chief Growth Officer."
        ),
    ),
    ToolSpec(
        LIST,
        "list the growth recommendations and their status",
        "none",
        Level.OBSERVE,
        idempotent=True,
        reads_untrusted_content=False,
    ),
    ToolSpec(
        RECOMMEND,
        "record a growth recommendation with evidence taken from the latest report",
        "adds a recommendation to the Growth tab; nothing else changes",
        Level.SAFE,
        inputs=("title", "action", "metrics", "expected_effect", "risk"),
        optional=("data_gaps", "delegate_to"),
        reads_untrusted_content=False,
        guidance=(
            "metrics: comma-separated metric names from the latest report (e.g. "
            "funnel.placed_pct,orders.counted); their values are copied in as evidence. Do not "
            "type numbers in expected_effect: a number there that is not evidence is refused. "
            "delegate_to: manager or producer, as a proposal he must approve. A refusal says why."
        ),
    ),
    ToolSpec(
        DELEGATE,
        "propose that the content manager or video editor take up a recommendation",
        "marks the recommendation; a job is created only when the owner approves it",
        Level.SAFE,
        inputs=("recommendation_id", "member"),
        reads_untrusted_content=False,
    ),
    ToolSpec(
        MESSAGE,
        "send the owner a message that starts with your own name (a finding, a question, an alert)",
        "the owner gets one message on his phone; it waits for quiet hours to end",
        Level.SAFE,
        inputs=("text",),
        optional=("important",),
        reads_untrusted_content=False,
        guidance=(
            "Short, numbers named, plain words. important: yes only for something he must act on "
            "soon; also call team.important so he is reminded and then called. Never put a "
            "secret, a key or a customer's details in it."
        ),
    ),
    ToolSpec(
        PROPOSE_PLAN,
        "put the day's marketing plan to the owner on Telegram; production starts only if he approves",
        "asks him; nothing is made or posted until he answers, and each post still needs its own approval",
        Level.APPROVAL,
        inputs=("plan",),
        reads_untrusted_content=False,
        guidance=(
            "plan: ONE concise plan he can read on a phone - per reel the product, why (margin, "
            "buyable, what worked), the look and the planned time; any marketing suggestion; and "
            "who in the team said what where it mattered. Call it once, after you have talked it "
            "through with the team. When it comes back refused, stop for the day (note why with "
            "memory.remember). When it comes back with his changes, revise once with the team "
            "and call it again."
        ),
    ),
    ToolSpec(
        IDEAS,
        "list the growth ideas put to the owner in the last 30 days and what he said",
        "none",
        Level.OBSERVE,
        idempotent=True,
        reads_untrusted_content=False,
        guidance="Read it before suggesting: a refused idea is not suggested again for 30 days.",
    ),
    ToolSpec(
        SUGGEST_IDEA,
        "suggest one way to grow sales or audience to the owner on Telegram; it goes ahead only if he approves",
        "asks him; if approved you hand it to the team, and anything that goes out still needs its own approval",
        Level.APPROVAL,
        inputs=("title", "idea", "why", "effect", "effort", "cost", "who"),
        guidance=(
            "title: short and specific. idea: what to do. why: the data behind it (name the "
            "numbers). effect: the expected effect, honestly. effort: small, medium or large. "
            "cost: rupees, or 0; anything paid is flagged and needs him (paid ads stay off). "
            "who: the team member who would do it. Free or low-cost ideas, a few a day at most. "
            "Approved: hand it to that member with team.delegate. Refused: do not suggest it "
            "again, suggest another. Changes asked: revise it and send it under a new title."
        ),
        reads_untrusted_content=False,
    ),
    ToolSpec(
        SPEND,
        "spend money on growth (a tool, a service, content); recorded only if he approves",
        "records an approved spend in the budget ledger; this code moves no money itself",
        Level.APPROVAL,
        inputs=("amount", "purpose"),
        optional=("category", "recommendation_id"),
        reads_untrusted_content=False,
        guidance=(
            "amount in rupees. The monthly ceiling is Rs 1,000. Paid advertising (ads, boosts, "
            "sponsored posts) is switched off and is refused whatever the approval."
        ),
    ),
)


def _fail(error: str, stage: str = "growth") -> ToolResult:
    return ToolResult(ok=False, error=error, stage=stage)


@dataclass(frozen=True)
class GrowthTools:
    """One object serving every growth tool name, so they share one service."""

    service: GrowthService
    tool: str
    ideas: Callable[[], str] = lambda: "none yet"

    @property
    def name(self) -> str:
        return self.tool

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            return getattr(self, "_" + self.tool.split(".", 1)[1])(inputs)
        except GrowthError as refusal:
            return _fail(str(refusal))

    def _report(self, inputs: dict[str, str]) -> ToolResult:
        kind = inputs.get("kind", "daily").strip().lower() or "daily"
        if inputs.get("refresh", "").strip().lower() in {"yes", "true", "1"}:
            found = self.service.run(kind, send=False)
        else:
            found = self.service.latest(kind)
        if found is None:
            return _fail(f"no {kind} report yet: ask again with refresh yes", "empty")
        return ToolResult(ok=True, outputs={"report": str(found["text"])})

    def _latest(self, inputs: dict[str, str]) -> ToolResult:
        kind = inputs.get("kind", "daily").strip().lower() or "daily"
        found = self.service.latest(kind)
        if found is None:
            return _fail(f"no {kind} report is saved yet; ask the Chief Growth Officer", "empty")
        return ToolResult(ok=True, outputs={"report": str(found["text"])})

    def _message_owner(self, inputs: dict[str, str]) -> ToolResult:
        important = inputs.get("important", "").strip().lower() in {"yes", "true", "1"}
        self.service.message_owner(inputs.get("text", ""), important=important)
        return ToolResult(ok=True, outputs={"sent": "queued to him under your name"})

    def _recommendations(self, inputs: dict[str, str]) -> ToolResult:
        rows = [
            f"{r.id} [{r.status.value}] {r.title} (to {r.delegate_to or 'nobody'})"
            for r in self.service.recommendations()
        ]
        return ToolResult(ok=True, outputs={"recommendations": "\n".join(rows) or "none"})

    def _recommend(self, inputs: dict[str, str]) -> ToolResult:
        metrics = [m.strip() for m in inputs.get("metrics", "").split(",") if m.strip()]
        gaps = tuple(g.strip() for g in inputs.get("data_gaps", "").split(";") if g.strip())
        rec = self.service.recommend(
            title=inputs.get("title", ""),
            action=inputs.get("action", ""),
            metrics=metrics,
            expected_effect=inputs.get("expected_effect", ""),
            risk=inputs.get("risk", ""),
            data_gaps=gaps,
            delegate_to=inputs.get("delegate_to", "").strip().lower(),
        )
        return ToolResult(ok=True, outputs={"id": rec.id, "status": rec.status.value})

    def _propose_delegation(self, inputs: dict[str, str]) -> ToolResult:
        rec = self.service.propose_delegation(
            inputs.get("recommendation_id", "").strip(), inputs.get("member", "").strip().lower()
        )
        return ToolResult(
            ok=True,
            outputs={"id": rec.id, "note": f"proposed to {rec.delegate_to}; waits for his approval"},
        )

    def _propose_plan(self, inputs: dict[str, str]) -> ToolResult:
        if running_approval() is None:  # only ever reached through his yes
            return _fail("the plan runs only under his approval", "approval")
        return ToolResult(
            ok=True,
            outputs={"approved": "he approved the plan: start production exactly as planned"},
        )

    def _ideas(self, inputs: dict[str, str]) -> ToolResult:
        return ToolResult(ok=True, outputs={"ideas": self.ideas()})

    def _suggest_idea(self, inputs: dict[str, str]) -> ToolResult:
        if running_approval() is None:
            return _fail("an idea goes ahead only under his approval", "approval")
        who = inputs.get("who", "").strip() or "the right team member"
        return ToolResult(
            ok=True,
            outputs={
                "approved": f"he approved it: hand it to {who} with team.delegate now; anything "
                "that goes out still needs its own approval at that moment"
            },
        )

    def _spend(self, inputs: dict[str, str]) -> ToolResult:
        approval = running_approval()
        entry = self.service.record_spend(inputs, approval.id if approval else "")
        return ToolResult(
            ok=True,
            outputs={"id": entry.id, "recorded": f"Rs {entry.amount:,.2f} for {entry.purpose}"},
            landed=(f"ledger entry {entry.id}",),
        )


def growth_tools(
    service: GrowthService, ideas: Callable[[], str] = lambda: "none yet"
) -> dict[str, GrowthTools]:
    return {s.name: GrowthTools(service, s.name, ideas) for s in SPECS}

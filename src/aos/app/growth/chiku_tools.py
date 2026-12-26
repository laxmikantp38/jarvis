"""Kabir's tools for Chiku (the Muse agent): write a brief, review the reel that comes back.

`growth.brief_chiku` writes a brief into the outbox Chiku pulls from; `growth.review_chiku_reel`
looks at the returned reel and either accepts it (it goes on to music and the owner's Telegram
approval card) or asks for a revision (at most two). `growth.chiku_briefs` lists them. None of
them spends money, publishes or reaches a network.
"""

from __future__ import annotations

from dataclasses import dataclass

from aos.app.marketing.chiku.briefs import BriefDesk, DeskRefused
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.domain.marketing.brief import BriefRefused
from aos.ports.execution import ToolResult

BRIEF = "growth.brief_chiku"
REVIEW = "growth.review_chiku_reel"
BRIEFS = "growth.chiku_briefs"

SPECS = (
    ToolSpec(
        BRIEF,
        "write a brief for Chiku (the Muse agent) to make one GHUMR reel; Chiku pulls it",
        "puts a brief file in the outbox; no money is spent and nothing is published",
        Level.SAFE,
        inputs=(
            "product_name",
            "product_url",
            "price_inr",
            "sizes",
            "colourway",
            "angle",
            "beat_hook",
            "beat_craft_detail",
            "beat_movement",
            "beat_hero_return",
            "mood",
            "music_type",
            "caption_direction",
        ),
        reads_untrusted_content=False,
        guidance=(
            "Only after the owner approved today's plan; it counts against the day's reel limit. "
            "Take name, url, price and sizes from the product page (marketing.products), ONE "
            "colourway. angle: the hook line. beat_*: what to SHOW in each of the four beats "
            "(hook = one clean full-length or close frame; craft detail = embroidery, zari, weave; "
            "movement = twirl, walk, drape; hero return = clean full-length). mood and music_type: "
            "a hint for the music pick (e.g. festive, romantic Bollywood). caption_direction: "
            "warm Hinglish in Roman letters. No price, discount, COD, urgency, the words UGC or "
            "AI in any creative field, and nothing that needs a paid generator: those are refused."
        ),
    ),
    ToolSpec(
        REVIEW,
        "look at the reel Chiku returned for a brief, then accept it or ask for a revision",
        "accept lets it go on to music and the owner's approval card; revise writes revision N+1",
        Level.SAFE,
        inputs=("brief_id",),
        optional=("decision", "feedback"),
        reads_untrusted_content=False,
        guidance=(
            "brief_id is the job_id of the brief (shown when the reel arrives). Call it with no "
            "decision first to read the checks (length, colourway, product, claims). decision: "
            "accept, or revise with specific feedback (what to change, in which beat). At most 2 "
            "revisions; the next reel goes to the owner as it is. Use marketing.describe_video "
            "on the reel to look at the first frame and the colourway before you decide."
        ),
    ),
    ToolSpec(
        BRIEFS,
        "list the briefs written for Chiku and their state",
        "none",
        Level.OBSERVE,
        idempotent=True,
        reads_untrusted_content=False,
    ),
)


@dataclass(frozen=True)
class ChikuBriefTools:
    desk: BriefDesk
    tool: str

    @property
    def name(self) -> str:
        return self.tool

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            return getattr(self, "_" + self.tool.split(".", 1)[1])(inputs)
        except (BriefRefused, DeskRefused) as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="brief")

    def _brief_chiku(self, i: dict[str, str]) -> ToolResult:
        record = self.desk.create(
            name=i.get("product_name", ""),
            url=i.get("product_url", ""),
            price_inr=i.get("price_inr", ""),
            sizes=i.get("sizes", ""),
            colourway=i.get("colourway", ""),
            angle=i.get("angle", ""),
            shots={
                "hook": i.get("beat_hook", ""),
                "craft_detail": i.get("beat_craft_detail", ""),
                "movement": i.get("beat_movement", ""),
                "hero_return": i.get("beat_hero_return", ""),
            },
            mood=i.get("mood", ""),
            music_type=i.get("music_type", ""),
            caption_direction=i.get("caption_direction", ""),
        )
        return ToolResult(
            ok=True,
            outputs={
                "brief_id": record["job_id"],
                "note": "in the outbox; Chiku pulls it; no reel in 6 hours means it expires",
            },
            landed=(f"brief {record['job_id']}",),
        )

    def _review_chiku_reel(self, i: dict[str, str]) -> ToolResult:
        job_id = i.get("brief_id", "").strip()
        decision = i.get("decision", "").strip().lower()
        if decision == "accept":
            done = self.desk.accept(job_id)
        elif decision == "revise":
            done = self.desk.revise(job_id, i.get("feedback", ""))
        elif decision:
            return ToolResult(ok=False, error="decision is accept or revise", stage="brief")
        else:
            seen = self.desk.look(job_id)
            problems = seen["checks"]["problems"]
            return ToolResult(
                ok=True,
                outputs={
                    "checks": "; ".join(problems) or "no problems found",
                    "length_seconds": str(seen["checks"]["seconds"]),
                    "colourway": str(seen["checks"]["colourway"]),
                    "revision": str(seen["brief"]["revision"]),
                    "next": "call again with decision accept, or revise and feedback",
                },
            )
        return ToolResult(ok=True, outputs={k: str(v) for k, v in done.items()})

    def _chiku_briefs(self, i: dict[str, str]) -> ToolResult:
        rows = [
            f"{r['job_id']} rev {r['revision']} [{r['status']}] {r['product']['name']}"
            for r in self.desk.listing()[:20]
        ]
        return ToolResult(ok=True, outputs={"briefs": "\n".join(rows) or "none"})


def chiku_brief_tools(desk: BriefDesk) -> dict[str, ChikuBriefTools]:
    return {s.name: ChikuBriefTools(desk, s.name) for s in SPECS}

"""The decision journal, the experiment log, and Sunday's review.

These three pages are the difference between a system that remembers what
happened and one that can be argued with. A decision shows whether it still
holds; an experiment shows whether it concluded; the review shows the three
things that follow from both.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from aos.domain.judgement.decision import Status
from aos.domain.judgement.experiment import Phase
from aos.entrypoints.api.render import Chrome, empty, instrument, page, table

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

_DECISION_STRIPE = {
    Status.ACTIVE: "ok",
    Status.SUPERSEDED: "idle",
    Status.INVALIDATED: "warn",
}

_PHASE_STRIPE = {Phase.RUNNING: "idle", Phase.DUE: "warn", Phase.CONCLUDED: "ok"}


def register_judgement_pages(app: FastAPI, runtime: Runtime, chrome: Callable[[], Chrome]) -> None:
    @app.get("/decisions", response_class=HTMLResponse)
    def decisions() -> str:
        found = runtime.decisions.all()
        if not found:
            body = empty(
                "Nothing recorded",
                "Capture one from anywhere: ",
                "decide we will not build the app because there are no android users",
            )
        else:
            body = table(
                ["Decided", "What", "Because", "Revisit when", "Still holds"],
                [
                    [
                        f"{d.decided_on:%d %b %y}",
                        d.statement,
                        d.reasoning,
                        d.review.describe(),
                        "yes" if d.still_holds else d.status.value,
                    ]
                    for d in found
                ],
            )
        return page(
            chrome(),
            "/decisions",
            "Decisions",
            "What was chosen, why, and whether it still holds.",
            body,
        )

    @app.get("/experiments", response_class=HTMLResponse)
    def experiments() -> str:
        today = runtime.clock.now_local().date()
        found = runtime.experiments.all()
        if not found:
            body = empty(
                "Nothing running",
                "An experiment needs a number before it starts: ",
                "experiment daily posting takes views 400 to 1000",
            )
        else:
            body = table(
                ["Hypothesis", "Metric", "From", "To", "Reached", "Phase", "Learned"],
                [
                    [
                        e.hypothesis,
                        e.metric,
                        str(e.baseline),
                        str(e.target),
                        str(e.result) if e.result is not None else "-",
                        e.phase(today).value,
                        e.learned or "-",
                    ]
                    for e in found
                ],
            )

        due = [e for e in found if e.phase(today) is Phase.DUE]
        nudge = (
            instrument(
                "Due a verdict",
                "".join(
                    f'<p class="sub" style="margin:0 0 8px">{e.hypothesis} - '
                    f"ended {e.ends_on:%d %b}. Say: conclude {e.id} &lt;result&gt; "
                    f"&lt;what you learned&gt;</p>"
                    for e in due
                ),
                stripe="warn",
                pill=str(len(due)),
            )
            if due
            else ""
        )

        return page(
            chrome(),
            "/experiments",
            "Experiments",
            "Hypotheses that reach a conclusion. Inconclusive is allowed.",
            nudge + instrument("All of them", body),
        )

    @app.get("/review", response_class=HTMLResponse)
    def review() -> str:
        composed = runtime.review.compose()
        sections = "".join(
            instrument(
                section.heading,
                "".join(
                    f'<p class="sub" style="margin:0 0 6px">{line}</p>'
                    for line in (section.lines or (section.unknown,))
                ),
                stripe="idle" if section.has_content else "ok",
            )
            for section in composed.sections
        )
        focus = instrument(
            "Three things for next week",
            "".join(
                f'<p class="sub" style="margin:0 0 6px"><b>{n}.</b> {item}</p>'
                for n, item in enumerate(composed.focus, 1)
            )
            or empty("Not enough yet", "A week of real use and this will have an opinion."),
            stripe="warn",
            pill="exactly three",
        )
        return page(
            chrome(),
            "/review",
            "Review",
            f"Week of {composed.week_of:%d %b %Y}. Ends in three things, not twenty.",
            '<div class="grid">' + focus + sections + "</div>",
        )

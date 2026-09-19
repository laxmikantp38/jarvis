"""Today: one recommendation, the day around it, and the reasoning behind both.

Kept out of the app factory so neither grows past the size a person can hold
in their head (AD-20).
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from aos.app.deciding import day_shape
from aos.app.deciding.advisor import Recommendation
from aos.domain.planning.plan import Plan
from aos.domain.priority.scoring import Band
from aos.entrypoints.api.render import Chrome, empty, instrument, kv, page, table

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

# The window the page assumes when nobody has said how long they have.
ASSUMED_WINDOW_MINUTES = 60

_STRIPE = {Band.P1: "crit", Band.P2: "warn", Band.P3: "idle", Band.P4: "idle"}


def register_plan_pages(app: FastAPI, runtime: Runtime, chrome: Callable[[], Chrome]) -> None:
    @app.get("/today", response_class=HTMLResponse)
    def today() -> str:
        on = runtime.clock.now_local().date()
        recommendation = runtime.advisor.what_now(ASSUMED_WINDOW_MINUTES)

        headline = _headline(recommendation)

        plan = runtime.advisor.plan_today(
            commitments=day_shape.for_day(on),
            day_start=day_shape.DAY_START,
            day_end=day_shape.DAY_END,
            protected=frozenset({"railzy"}),
            on=on,
        )
        schedule = instrument(
            f"{on:%A} as planned",
            table(
                ["Start", "Work", "Band", "Minutes"],
                [
                    [
                        f"{p.start:%H:%M}",
                        p.candidate.title,
                        p.candidate.band.value,
                        str(p.candidate.minutes),
                    ]
                    for p in plan.placements
                ],
            )
            if plan.placements
            else empty("Nothing scheduled", "Capture some work and it will appear here."),
        )

        return page(
            chrome(),
            "/today",
            "Today",
            "One thing to do now, and a day with slack left in it.",
            '<div class="grid">'
            + headline
            + schedule
            + _capacity(plan)
            + _not_today(plan)
            + _worth_dropping(runtime)
            + "</div>",
        )

    @app.get("/ranking", response_class=HTMLResponse)
    def ranking() -> str:
        ranked = runtime.advisor.scored()
        if not ranked:
            body = empty("Nothing open", "There is nothing to rank.")
        else:
            body = table(
                ["#", "Work", "Project", "Band", "Score", "Because"],
                [
                    [
                        str(index),
                        task.title,
                        task.project_key,
                        result.band.value,
                        f"{result.value:.2f}",
                        result.why(),
                    ]
                    for index, (task, result) in enumerate(ranked, 1)
                ],
            )
        return page(
            chrome(),
            "/ranking",
            "Ranking",
            "Every open item, scored the same way, with the reason attached.",
            body,
        )


def _headline(recommendation: Recommendation) -> str:
    task, result = recommendation.task, recommendation.score
    if task is None or result is None:
        return instrument("Do this now", empty("Nothing to start", recommendation.reason))

    confidence = (
        "measured" if result.fully_measured else f"{result.estimated_inputs} inputs estimated"
    )
    return instrument(
        "Do this now",
        f'<div class="big">{escape(task.title)}</div>'
        f'<p class="sub" style="margin:6px 0 0">{escape(recommendation.reason)}</p>'
        + kv("band", result.band.value)
        + kv("score", f"{result.value:.2f}")
        + kv("confidence", confidence),
        stripe=_STRIPE[result.band],
        pill=result.band.value,
    )


def _capacity(plan: Plan) -> str:
    return instrument(
        "Capacity",
        kv("discretionary", f"{plan.available_minutes} min")
        + kv("planned", f"{plan.planned_minutes} min")
        + kv("held back", f"{plan.buffer_minutes} min"),
        stripe="crit" if plan.is_overcommitted else "ok",
        pill="overcommitted" if plan.is_overcommitted else "",
    )


def _not_today(plan: Plan) -> str:
    if not plan.dropped:
        return ""
    return instrument(
        "Not today",
        table(["Work", "Why not"], [[d.candidate.title, d.reason] for d in plan.dropped]),
        stripe="idle",
    )


def _worth_dropping(runtime: Runtime) -> str:
    candidates = runtime.advisor.stop_doing()
    if not candidates:
        return ""
    return instrument(
        "Worth dropping",
        table(
            ["Work", "Why", "Suggestion"],
            [[c.task.title, c.reason, c.disposition] for c in candidates],
        ),
        stripe="warn",
    )

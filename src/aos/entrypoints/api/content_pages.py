"""The content calendar, and the arithmetic behind the gap.

Seven uploads a week against three days of filming. The page exists to make
that subtraction visible on a Monday rather than at 23:00 on a Thursday, so
the supply gap is at the top and the calendar is underneath it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from aos.app.intake.content_commands import HORIZON_DAYS, TRAVEL_DAYS
from aos.domain.content import calendar
from aos.domain.content.performance import by_format, by_platform, compare
from aos.entrypoints.api.render import Chrome, empty, instrument, kv, page, table

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime


def register_content_pages(app: FastAPI, runtime: Runtime, chrome: Callable[[], Chrome]) -> None:
    @app.get("/content", response_class=HTMLResponse)
    def content() -> str:
        today = runtime.clock.now_local().date()
        items = runtime.reels.all()
        clips = runtime.footage.get().clips_available

        plan = calendar.build(
            items=items,
            from_day=today,
            horizon_days=HORIZON_DAYS,
            footage_clips=clips,
            travel_days=TRAVEL_DAYS,
        )
        gap = calendar.supply_gap(items=items, days_to_fill=HORIZON_DAYS, clips=clips)

        supply = instrument(
            "Footage against appetite",
            f'<div class="big">{gap.shortfall or "0"}</div>'
            f'<p class="sub" style="margin:6px 0 0">{gap.describe()}</p>'
            + kv("days to fill", str(gap.days_to_fill))
            + kv("clips in hand", str(gap.clips_available))
            + kv("footage-light planned", str(gap.footage_light_planned)),
            stripe="crit" if gap.is_short else "ok",
            pill="short" if gap.is_short else "",
        )

        week = instrument(
            "The next seven days",
            table(
                ["Day", "What", "Stage"],
                [
                    [
                        f"{day.on:%a %d %b}",
                        "; ".join(i.idea for i in day.items) or "nothing",
                        "; ".join(i.stage.value for i in day.items) or "-",
                    ]
                    for day in plan.days
                ],
            ),
            stripe="warn" if plan.is_thin else "ok",
            pill=f"{plan.ready_count} ready" if plan.ready_count else "empty",
        )

        gaps = (
            instrument(
                "Days with nothing ready",
                table(
                    ["Day", "Why", "What to do"],
                    [[f"{g.on:%a %d %b}", g.reason, g.suggestion] for g in plan.gaps],
                ),
                stripe="warn",
                pill=str(len(plan.gaps)),
            )
            if plan.gaps
            else ""
        )

        return page(
            chrome(),
            "/content",
            "Content",
            "Seven uploads a week, three days of filming. The gap is the point.",
            '<div class="grid">'
            + supply
            + week
            + gaps
            + _pipeline(runtime)
            + _patterns(runtime)
            + "</div>",
        )


def _pipeline(runtime: Runtime) -> str:
    items = runtime.reels.all()
    if not items:
        return instrument(
            "Everything in flight",
            empty("No ideas yet", "Capture one in four words: ", "idea dubai airport walkthrough"),
        )
    return instrument(
        "Everything in flight",
        table(
            ["Idea", "Format", "Stage", "Missing copy"],
            [
                [
                    item.idea,
                    item.content_format.value,
                    item.stage.value,
                    ", ".join(p.value for p in item.missing_copy) or "-",
                ]
                for item in items
            ],
        ),
    )


def _patterns(runtime: Runtime) -> str:
    items = runtime.reels.all()
    readings = runtime.reels.readings()
    if not readings:
        return instrument(
            "What works",
            empty(
                "Nothing measured",
                "Performance is entered by hand at this stage - no analytics integration yet.",
            ),
        )

    findings = [
        found.describe()
        for cohorts in (by_format(items, readings), by_platform(readings))
        if (found := compare(cohorts)) is not None
    ]
    body = (
        "".join(f'<p class="sub" style="margin:0 0 8px">{f}</p>' for f in findings)
        if findings
        else empty(
            "Nothing stands out",
            f"{len(readings)} measured. That is a real answer, not a missing one.",
        )
    )
    return instrument("What works", body)

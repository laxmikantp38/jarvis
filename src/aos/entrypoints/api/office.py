"""The office floor, rendered two ways.

The list is the default and the office is a toggle, because the spec is
explicit that comprehension beats the metaphor. A floor plan that takes three
seconds to read is worse than five rows that take one.

The isometric view is inline CSS over the same data - no canvas, no animation
loop, no framework. It costs nothing to leave open all day, which is the only
way a dashboard gets looked at.
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import HTMLResponse

from aos.domain.office.roles import Desk, DeskState, Floor, Role, build_floor
from aos.entrypoints.api.render import Chrome, instrument, kv, page, table

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

_STRIPE = {
    DeskState.IDLE: "idle",
    DeskState.WORKING: "ok",
    DeskState.AWAITING_APPROVAL: "warn",
    DeskState.BLOCKED: "crit",
}

# Desk positions on the floor, in grid cells. Fixed so the room does not
# rearrange itself between refreshes.
_SEATS = {
    Role.ENGINEER: (1, 1),
    Role.ANALYST: (3, 1),
    Role.WRITER: (1, 3),
    Role.OPERATOR: (3, 3),
    Role.ASSISTANT: (2, 5),
}

_FLOOR_CSS = """
<style>
.floor{position:relative;height:340px;margin:8px 0 4px;
 transform:rotateX(55deg) rotateZ(-45deg);transform-style:preserve-3d}
.desk{position:absolute;width:104px;height:70px;border-radius:6px;
 border:1px solid rgba(120,200,255,.35);background:rgba(10,24,40,.75);
 box-shadow:0 10px 24px rgba(0,0,0,.45);padding:7px 9px}
.desk b{display:block;font-size:11px;letter-spacing:.08em;text-transform:uppercase}
.desk span{display:block;font-size:10px;opacity:.75;margin-top:3px;line-height:1.25}
.desk.ok{border-color:rgba(90,240,170,.6);box-shadow:0 0 18px rgba(90,240,170,.25)}
.desk.warn{border-color:rgba(255,200,90,.7);box-shadow:0 0 18px rgba(255,200,90,.3)}
.desk.crit{border-color:rgba(255,110,110,.75);box-shadow:0 0 18px rgba(255,110,110,.3)}
.desk.idle{opacity:.45}
.corner{position:absolute;right:0;bottom:0;width:150px;height:96px;border-radius:8px;
 border:1px dashed rgba(150,210,255,.4);background:rgba(8,20,34,.6);padding:9px}
@media (prefers-reduced-motion: reduce){.floor{transform:none}}
@media (max-width: 720px){.floor{transform:none;height:auto}
 .desk,.corner{position:static;width:auto;height:auto;margin:0 0 8px}}
</style>
"""


def register_office(app: FastAPI, runtime: Runtime, chrome: Callable[[], Chrome]) -> None:
    @app.get("/office", response_class=HTMLResponse)
    def office(http: HttpRequest) -> str:
        floor = _current(runtime)
        as_room = http.query_params.get("view") == "office"

        toggle = (
            '<p class="sub">'
            + ("<b>List</b> · " if not as_room else '<a href="/office">List</a> · ')
            + ("<b>Office</b>" if as_room else '<a href="/office?view=office">Office</a>')
            + "</p>"
        )

        body = _room(floor) if as_room else _list(floor)
        return page(
            chrome(),
            "/office",
            "Office",
            _honesty(floor),
            toggle + body + _totals(floor),
        )


def _current(runtime: Runtime) -> Floor:
    now = runtime.clock.now_utc()
    return build_floor(
        actions=runtime.executor.actions.recent(100),
        pending=runtime.executor.approvals.pending(),
        now=now,
    )


def _honesty(floor: Floor) -> str:
    """The subtitle says what this is, so the metaphor cannot mislead."""
    if floor.is_quiet:
        return "Nobody is working. These are roles, not running processes."
    return (
        f"{floor.busy} of {len(floor.desks)} desks active. "
        "Roles are a view over what ran, not parallel workers."
    )


def _list(floor: Floor) -> str:
    return instrument(
        "Who is working",
        table(
            ["Role", "State", "On", "For", "Today", "Failed"],
            [
                [
                    desk.role.value,
                    desk.state.value,
                    desk.doing or "-",
                    desk.elapsed(floor.now),
                    str(desk.actions_today),
                    str(desk.failures_today) if desk.failures_today else "-",
                ]
                for desk in floor.desks
            ],
        ),
        stripe="warn" if floor.waiting_on_you else "idle",
        pill=f"{len(floor.waiting_on_you)} waiting" if floor.waiting_on_you else "",
    )


def _room(floor: Floor) -> str:
    desks = "".join(_seat(desk, floor) for desk in floor.desks)
    corner = (
        '<div class="corner"><b>Owner</b>'
        f"<span>{len(floor.waiting_on_you)} waiting on you</span>"
        '<span><a href="/agent">Approvals →</a></span></div>'
    )
    return _FLOOR_CSS + instrument("The floor", f'<div class="floor">{desks}{corner}</div>')


def _seat(desk: Desk, floor: Floor) -> str:
    column, row = _SEATS[desk.role]
    doing = escape(desk.doing or "nothing")
    return (
        f'<div class="desk {_STRIPE[desk.state]}" '
        f'style="left:{column * 120}px;top:{row * 52}px">'
        f"<b>{escape(desk.role.value)}</b>"
        f"<span>{escape(desk.state.value)}</span>"
        f"<span>{doing}</span>"
        f"<span>{desk.elapsed(floor.now)}</span>"
        f"</div>"
    )


def _totals(floor: Floor) -> str:
    return instrument(
        "Today",
        kv("actions", str(sum(d.actions_today for d in floor.desks)))
        + kv("failed or refused", str(sum(d.failures_today for d in floor.desks)))
        + kv("waiting on you", str(len(floor.waiting_on_you)))
        # No model has been called yet, so a cost figure would be a fiction.
        + kv("model cost", "nothing has called a model yet"),
    )

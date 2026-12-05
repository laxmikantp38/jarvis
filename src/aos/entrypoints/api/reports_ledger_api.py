"""Goals and money for the Reports page: reads, and the forms that add to them.

The numbers come from the same engines as before (pace and the ledger); nothing is
estimated here. A refusal from the domain (a target of zero, a probability on money
that has arrived) comes back as a sentence for the form to show.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.app.finance.ledger import EarningDetail, ExpenseDetail
from aos.domain.finance.money import Money
from aos.domain.finance.records import (
    Certainty,
    ExpenseCategory,
    ExpenseRecord,
    Recurrence,
    RevenueRecord,
    Stream,
)
from aos.domain.goals.goal import Goal, GoalType
from aos.domain.goals.pace import assess
from aos.entrypoints.api.guard import json_body, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
LISTED = 25
"""How many of the newest earnings and expenses the page lists."""


def _refuse(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "message": message}, status_code=status)


def _paise(goal: Goal, value: Decimal) -> str:
    return goal.describe_value(value)


def _goal_json(goal: Goal, today: date) -> dict[str, Any]:
    result = assess(goal, today)
    progress = goal.progress()
    pace: dict[str, Any] | None = None
    if result.projects:
        pace = {
            "needed_per_month": _paise(goal, result.required.per_month),
            "running_per_month": _paise(goal, result.actual.per_month),
            "projected": _paise(goal, result.projected) if result.projected is not None else "",
            "gap": _paise(goal, result.gap) if result.gap is not None else "",
        }
    money = goal.goal_type is GoalType.MONETARY
    return {
        "key": goal.key,
        "name": goal.name,
        "parent": goal.parent_key or "",
        "type": goal.goal_type.value,
        "unit": goal.unit,
        "allocated": goal.allocated,
        "target": _paise(goal, goal.target_or_zero) if goal.allocated else "",
        "target_input": (
            float(goal.target_or_zero / 100 if money else goal.target_or_zero)
            if goal.allocated
            else None
        ),
        "current": _paise(goal, goal.current),
        "progress": round(float(progress) * 100, 1) if progress is not None else None,
        "deadline": goal.deadline.isoformat(),
        "days_left": result.days_remaining,
        "status": goal.status.value,
        "verdict": result.verdict.value,
        "confidence": result.confidence.value,
        "limiting_factor": result.limiting_factor,
        "pace": pace,
    }


def goals_of(runtime: Runtime) -> dict[str, Any]:
    today = runtime.clock.now_local().date()
    standing = runtime.goal_engine.standing()
    return {
        "goals": [_goal_json(g, today) for g in runtime.goals.all()],
        "explanation": standing.explanation if standing else "",
        "configured": standing is not None,
    }


def _record_json(record: RevenueRecord | ExpenseRecord) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": record.id,
        "amount": record.amount.format(),
        "amount_inr": float(record.amount.major),
        "occurred_on": record.occurred_on.isoformat(),
        "note": record.note,
    }
    if isinstance(record, RevenueRecord):
        return {
            **base,
            "stream": record.stream.value,
            "certainty": record.certainty.value,
            "probability": record.probability,
        }
    return {
        **base,
        "category": record.category.value,
        "project": record.project_key or "",
        "recurrence": record.recurrence.value,
    }


def money_of(runtime: Runtime) -> dict[str, Any]:
    ledger = runtime.ledger
    position = ledger.position()
    earnings = sorted(ledger.revenue.all(), key=lambda r: r.occurred_on, reverse=True)
    expenses = sorted(ledger.expenses.all(), key=lambda r: r.occurred_on, reverse=True)
    return {
        "position": {
            "gross": position.gross.format(),
            "spent": position.expenses.format(),
            "net": position.net.format(),
            "loss_making": position.loss_making,
            "burn": ledger.monthly_burn().format(),
            "pipeline": ledger.pipeline().format(),
            "slipped": len(ledger.slipped()),
        },
        "projects": [
            {
                "key": p.project_key,
                "gross": p.position.gross.format(),
                "spent": p.position.expenses.format(),
                "net": p.position.net.format(),
            }
            for p in ledger.by_project()
        ],
        "warnings": [
            f"{c.project_key} costs {c.monthly_cost.format()} a month and has {c.reason}."
            for c in ledger.cancel_candidates()
        ],
        "earnings": [_record_json(r) for r in earnings[:LISTED]],
        "expenses": [_record_json(r) for r in expenses[:LISTED]],
        "options": {
            "streams": [s.value for s in Stream],
            "certainties": [c.value for c in Certainty],
            "categories": [c.value for c in ExpenseCategory],
            "recurrences": [r.value for r in Recurrence],
            "projects": [p.key for p in runtime.projects.all()],
        },
    }


def _amount(body: dict[str, Any]) -> Money:
    try:
        value = Decimal(str(body.get("amount", "")).replace(",", "").strip())
    except InvalidOperation as bad:
        msg = "Give the amount in rupees, like 40000."
        raise ValueError(msg) from bad
    if not value.is_finite() or value <= 0:
        msg = "The amount must be more than zero."
        raise ValueError(msg)
    return Money.of(value)


def _day(body: dict[str, Any], today: date) -> date:
    raw = text(body, "occurred_on").strip()
    if not raw:
        return today
    try:
        return date.fromisoformat(raw)
    except ValueError as bad:
        msg = "Give the date like 2026-11-28."
        raise ValueError(msg) from bad


def _choice[E: (Stream, Certainty, ExpenseCategory, Recurrence)](
    kind: type[E], body: dict[str, Any], name: str, default: E
) -> E:
    raw = text(body, name).strip().lower() or default.value
    try:
        return kind(raw)
    except ValueError as bad:
        known = ", ".join(e.value for e in kind)
        msg = f"{name} must be one of: {known}."
        raise ValueError(msg) from bad


def _probability(body: dict[str, Any], certainty: Certainty) -> float:
    """Money that has arrived is certain; anything else carries a chance from 0 to 1 (0 is real)."""
    if certainty is Certainty.ACTUAL:
        return 1.0
    raw = body.get("probability")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return 1.0
    try:
        chance = float(raw)
    except (TypeError, ValueError) as bad:
        msg = "The probability is a number from 0 to 1."
        raise ValueError(msg) from bad
    if not 0.0 <= chance <= 1.0:
        msg = "The probability is a number from 0 to 1."
        raise ValueError(msg)
    return chance


def _refresh_goals(runtime: Runtime) -> None:
    """Roll money into the goals when the records change, so reading them never writes."""
    runtime.goal_engine.refresh_from_records()


def _earning(
    runtime: Runtime, body: dict[str, Any], record_id: str, made: datetime | None
) -> RevenueRecord:
    certainty = _choice(Certainty, body, "certainty", Certainty.ACTUAL)
    return RevenueRecord(
        id=record_id,
        amount=_amount(body),
        stream=_choice(Stream, body, "stream", Stream.OTHER),
        occurred_on=_day(body, runtime.clock.now_local().date()),
        recorded_at=made or datetime.now(UTC),
        certainty=certainty,
        probability=_probability(body, certainty),
        note=text(body, "note").strip()[:300],
    )


def add_earning(runtime: Runtime, body: dict[str, Any]) -> dict[str, Any]:
    today = runtime.clock.now_local().date()
    certainty = _choice(Certainty, body, "certainty", Certainty.ACTUAL)
    stream = _choice(Stream, body, "stream", Stream.OTHER)
    record = runtime.ledger.record_earning(
        _amount(body),
        stream,
        EarningDetail(
            certainty=certainty,
            occurred_on=_day(body, today),
            probability=_probability(body, certainty),
            note=text(body, "note").strip()[:300],
        ),
    )
    _refresh_goals(runtime)
    return {"ok": True, "message": f"Recorded {record.amount.format()} from {stream.value}."}


def edit_earning(runtime: Runtime, record_id: str, body: dict[str, Any]) -> dict[str, Any]:
    old = runtime.ledger.revenue.get(record_id)
    if old is None:
        msg = "There is no such earning."
        raise LookupError(msg)
    runtime.ledger.revenue.save(_earning(runtime, body, record_id, old.recorded_at))
    _refresh_goals(runtime)
    return {"ok": True, "message": "Earning saved."}


def delete_earning(runtime: Runtime, record_id: str) -> dict[str, Any]:
    if not runtime.ledger.revenue.delete(record_id):
        msg = "There is no such earning."
        raise LookupError(msg)
    _refresh_goals(runtime)
    return {"ok": True, "message": "Earning deleted."}


def _expense(
    runtime: Runtime, body: dict[str, Any], record_id: str, made: datetime | None
) -> ExpenseRecord:
    project = text(body, "project_key").strip().lower()
    if project and runtime.projects.get(project) is None:
        msg = "That project does not exist."
        raise ValueError(msg)
    return ExpenseRecord(
        id=record_id,
        amount=_amount(body),
        category=_choice(ExpenseCategory, body, "category", ExpenseCategory.OTHER),
        occurred_on=_day(body, runtime.clock.now_local().date()),
        recorded_at=made or datetime.now(UTC),
        project_key=project or None,
        recurrence=_choice(Recurrence, body, "recurrence", Recurrence.ONE_OFF),
        note=text(body, "note").strip()[:300],
    )


def add_expense(runtime: Runtime, body: dict[str, Any]) -> dict[str, Any]:
    today = runtime.clock.now_local().date()
    project = text(body, "project_key").strip().lower()
    if project and runtime.projects.get(project) is None:
        msg = "That project does not exist."
        raise ValueError(msg)
    category = _choice(ExpenseCategory, body, "category", ExpenseCategory.OTHER)
    record = runtime.ledger.record_expense(
        _amount(body),
        category,
        ExpenseDetail(
            project_key=project or None,
            recurrence=_choice(Recurrence, body, "recurrence", Recurrence.ONE_OFF),
            occurred_on=_day(body, today),
            note=text(body, "note").strip()[:300],
        ),
    )
    return {"ok": True, "message": f"Recorded {record.amount.format()} spent on {category.value}."}


def edit_expense(runtime: Runtime, record_id: str, body: dict[str, Any]) -> dict[str, Any]:
    old = runtime.ledger.expenses.get(record_id)
    if old is None:
        msg = "There is no such expense."
        raise LookupError(msg)
    runtime.ledger.expenses.save(_expense(runtime, body, record_id, old.recorded_at))
    return {"ok": True, "message": "Expense saved."}


def delete_expense(runtime: Runtime, record_id: str) -> dict[str, Any]:
    if not runtime.ledger.expenses.delete(record_id):
        msg = "There is no such expense."
        raise LookupError(msg)
    return {"ok": True, "message": "Expense deleted."}


def set_target(runtime: Runtime, key: str, body: dict[str, Any]) -> dict[str, Any]:
    goal = runtime.goals.get(key)
    if goal is None:
        msg = "There is no such goal."
        raise LookupError(msg)
    try:
        value = Decimal(str(body.get("target", "")).replace(",", "").strip())
    except InvalidOperation as bad:
        msg = "Give the target as a number."
        raise ValueError(msg) from bad
    if not value.is_finite() or value <= 0:
        msg = "A target of zero or less is not a target."
        raise ValueError(msg)
    stored = Decimal(Money.of(value).paise) if goal.goal_type is GoalType.MONETARY else value
    runtime.goals.save(replace(goal, target=stored))
    return {"ok": True, "message": f"Target for {goal.name} set."}


def register_ledger_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/reports/goals")
    def goals() -> JSONResponse:
        return JSONResponse(goals_of(runtime), headers=NO_STORE)

    @app.post("/api/reports/goals/{key}/target", dependencies=guard)
    async def target(key: str, http: HttpRequest) -> JSONResponse:
        try:
            return JSONResponse(set_target(runtime, key, await json_body(http)))
        except LookupError as missing:
            raise HTTPException(404, str(missing)) from missing
        except ValueError as refusal:
            return _refuse(str(refusal))

    @app.get("/api/reports/money")
    def money() -> JSONResponse:
        return JSONResponse(money_of(runtime), headers=NO_STORE)

    @app.post("/api/reports/money/earning", dependencies=guard)
    async def earning(http: HttpRequest) -> JSONResponse:
        try:
            return JSONResponse(add_earning(runtime, await json_body(http)))
        except ValueError as refusal:
            return _refuse(str(refusal))

    @app.post("/api/reports/money/expense", dependencies=guard)
    async def expense(http: HttpRequest) -> JSONResponse:
        try:
            return JSONResponse(add_expense(runtime, await json_body(http)))
        except ValueError as refusal:
            return _refuse(str(refusal))

    def run(work: Any) -> JSONResponse:
        try:
            return JSONResponse(work())
        except LookupError as missing:
            raise HTTPException(404, str(missing)) from missing
        except ValueError as refusal:
            return _refuse(str(refusal))

    @app.post("/api/reports/money/earning/{record_id}", dependencies=guard)
    async def earning_edit(record_id: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return run(lambda: edit_earning(runtime, record_id, body))

    @app.delete("/api/reports/money/earning/{record_id}", dependencies=guard)
    def earning_delete(record_id: str) -> JSONResponse:
        return run(lambda: delete_earning(runtime, record_id))

    @app.post("/api/reports/money/expense/{record_id}", dependencies=guard)
    async def expense_edit(record_id: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return run(lambda: edit_expense(runtime, record_id, body))

    @app.delete("/api/reports/money/expense/{record_id}", dependencies=guard)
    def expense_delete(record_id: str) -> JSONResponse:
        return run(lambda: delete_expense(runtime, record_id))

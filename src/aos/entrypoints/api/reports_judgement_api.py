"""Decisions, experiments and the weekly review for the Reports page.

What was chosen and why, what was tried on purpose, and the Sunday review that ends in
three things. The rules stay in the domain (a decision needs its reasoning, an
experiment needs a metric and a baseline); a refusal comes back as a sentence.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.common.timeutil import utc_now
from aos.domain.judgement.decision import Decision, ReviewTrigger, TriggerKind
from aos.domain.judgement.experiment import Conclusion, Experiment, plain
from aos.entrypoints.api.guard import json_body, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
DEFAULT_RUN_DAYS = 14
MAX_RUN_DAYS = 365


def _refuse(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "message": message}, status_code=status)


def _number(body: dict[str, Any], name: str, label: str) -> Decimal:
    try:
        value = Decimal(str(body.get(name, "")).replace(",", "").strip())
    except InvalidOperation as bad:
        msg = f"{label} must be a number."
        raise ValueError(msg) from bad
    if not value.is_finite():
        msg = f"{label} must be a number."
        raise ValueError(msg)
    return value


def decision_json(decision: Decision) -> dict[str, Any]:
    return {
        "id": decision.id,
        "statement": decision.statement,
        "reasoning": decision.reasoning,
        "decided_on": decision.decided_on.isoformat(),
        "revisit": decision.review.describe(),
        "status": decision.status.value,
        "still_holds": decision.still_holds,
        "note": decision.revisit_note,
        "expected": decision.expected,
        "alternatives": list(decision.alternatives),
    }


def _alternatives(raw: Any) -> tuple[str, ...]:
    """What was considered instead: a list, or lines of text."""
    items = raw if isinstance(raw, list) else str(raw or "").splitlines()
    return tuple(str(i).strip() for i in items if str(i).strip())


def add_decision(runtime: Runtime, body: dict[str, Any]) -> dict[str, Any]:
    today = runtime.clock.now_local().date()
    raw = text(body, "revisit_on").strip()
    if raw:
        try:
            review = ReviewTrigger(kind=TriggerKind.DATE, on=date.fromisoformat(raw))
        except ValueError as bad:
            msg = "Give the revisit date like 2026-12-31."
            raise ValueError(msg) from bad
    else:
        review = ReviewTrigger(kind=TriggerKind.NEVER)
    decision = Decision(
        id=uuid4().hex[:8],
        statement=text(body, "statement").strip(),
        reasoning=text(body, "reasoning").strip(),
        decided_on=today,
        recorded_at=utc_now(),
        review=review,
        expected=text(body, "expected").strip(),
        alternatives=_alternatives(body.get("alternatives")),
    )
    runtime.decisions.save(decision)
    return {"ok": True, "message": "Decision recorded."}


def invalidate_decision(runtime: Runtime, decision_id: str, body: dict[str, Any]) -> dict[str, Any]:
    found = runtime.decisions.get(decision_id)
    if found is None:
        msg = "There is no such decision."
        raise LookupError(msg)
    note = text(body, "note").strip()
    if not note:
        msg = "Say why it no longer holds."
        raise ValueError(msg)
    runtime.decisions.save(found.invalidated(note))
    return {"ok": True, "message": "Marked as no longer holding."}


def experiment_json(run: Experiment, today: date) -> dict[str, Any]:
    return {
        "id": run.id,
        "hypothesis": run.hypothesis,
        "metric": run.metric,
        "baseline": plain(run.baseline),
        "target": plain(run.target),
        "started_on": run.started_on.isoformat(),
        "ends_on": run.ends_on.isoformat(),
        "phase": run.phase(today).value,
        "result": plain(run.result) if run.result is not None else "",
        "conclusion": run.conclusion.value if run.conclusion else "",
        "learned": run.learned,
    }


def add_experiment(runtime: Runtime, body: dict[str, Any]) -> dict[str, Any]:
    today = runtime.clock.now_local().date()
    raw_days = body.get("days")
    try:
        days = (
            DEFAULT_RUN_DAYS if raw_days is None or str(raw_days).strip() == "" else int(raw_days)
        )
    except (TypeError, ValueError) as bad:
        msg = "Days to run must be a whole number."
        raise ValueError(msg) from bad
    if not 1 <= days <= MAX_RUN_DAYS:
        msg = f"An experiment runs for between 1 and {MAX_RUN_DAYS} days."
        raise ValueError(msg)
    hypothesis = text(body, "hypothesis").strip()
    run = Experiment(
        id=uuid4().hex[:8],
        hypothesis=hypothesis,
        action=text(body, "action").strip() or hypothesis,
        metric=text(body, "metric").strip(),
        baseline=_number(body, "baseline", "The starting number"),
        target=_number(body, "target", "The target"),
        started_on=today,
        ends_on=today + timedelta(days=days),
    )
    runtime.experiments.save(run)
    return {"ok": True, "message": f"Running until {run.ends_on:%d %b}."}


def conclude_experiment(runtime: Runtime, run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    run = runtime.experiments.get(run_id)
    if run is None:
        msg = "There is no such experiment."
        raise LookupError(msg)
    if run.conclusion is not None:
        msg = "That experiment already has its verdict."
        raise ValueError(msg)
    result = _number(body, "result", "The result")
    asked = text(body, "conclusion").strip().lower()
    try:
        verdict = Conclusion(asked) if asked else run.suggest(result)
    except ValueError as bad:
        msg = "The verdict must be worked, did not work, inconclusive or abandoned."
        raise ValueError(msg) from bad
    runtime.experiments.save(run.concluded(result, verdict, text(body, "learned").strip()))
    return {"ok": True, "message": f"Concluded: {verdict.value}."}


def review_of(runtime: Runtime) -> dict[str, Any]:
    composed = runtime.review.compose()
    return {
        "week_of": composed.week_of.isoformat(),
        "sections": [
            {
                "heading": section.heading,
                "lines": list(section.lines),
                "unknown": section.unknown,
            }
            for section in composed.sections
        ],
        "focus": list(composed.focus),
    }


def register_judgement_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    def guarded(work: Any) -> JSONResponse:
        try:
            return JSONResponse(work())
        except LookupError as missing:
            raise HTTPException(404, str(missing)) from missing
        except ValueError as refusal:
            return _refuse(str(refusal))

    @app.get("/api/reports/decisions")
    def decisions() -> JSONResponse:
        found = runtime.decisions.all()
        return JSONResponse({"decisions": [decision_json(d) for d in found]}, headers=NO_STORE)

    @app.post("/api/reports/decisions", dependencies=guard)
    async def decide(http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return guarded(lambda: add_decision(runtime, body))

    @app.post("/api/reports/decisions/{decision_id}/invalidate", dependencies=guard)
    async def invalidate(decision_id: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return guarded(lambda: invalidate_decision(runtime, decision_id, body))

    @app.get("/api/reports/experiments")
    def experiments() -> JSONResponse:
        today = runtime.clock.now_local().date()
        found = runtime.experiments.all()
        return JSONResponse(
            {"experiments": [experiment_json(e, today) for e in found]}, headers=NO_STORE
        )

    @app.post("/api/reports/experiments", dependencies=guard)
    async def experiment(http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return guarded(lambda: add_experiment(runtime, body))

    @app.post("/api/reports/experiments/{run_id}/conclude", dependencies=guard)
    async def conclude(run_id: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return guarded(lambda: conclude_experiment(runtime, run_id, body))

    @app.get("/api/reports/review")
    def review() -> JSONResponse:
        return JSONResponse(review_of(runtime), headers=NO_STORE)

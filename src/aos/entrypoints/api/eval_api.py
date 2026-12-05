"""Saved evaluation runs over HTTP: the list, and several runs compared side by side.

Read-only, and numbers only: the answers inside a run stay in its file. For a later AI Control
Center tab; the runs themselves are made by `eval` and `eval bench` on the command line.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from aos.app.eval.cases import EvalError
from aos.app.eval.report import compare_many, list_runs, load_run
from aos.common import paths

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def runs_dir(runtime: Runtime) -> Path:
    return paths.data_dir(runtime.settings.environment) / "eval"


def register_eval_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/eval/runs")
    def runs() -> JSONResponse:
        return JSONResponse({"runs": list_runs(runs_dir(runtime))}, headers=NO_STORE)

    @app.get("/api/eval/compare")
    def compare(labels: str = "") -> JSONResponse:
        wanted = [label.strip() for label in labels.split(",") if label.strip()]
        if not wanted:
            return JSONResponse(
                {"ok": False, "message": "give labels=a,b,... of saved runs"}, status_code=400
            )
        directory = runs_dir(runtime)
        loaded = []
        for label in wanted:
            try:
                loaded.append(load_run(directory, label))
            except EvalError:
                message = f"no saved evaluation run '{label}'"
                return JSONResponse({"ok": False, "message": message}, status_code=404)
        return JSONResponse({"ok": True, **compare_many(loaded)}, headers=NO_STORE)

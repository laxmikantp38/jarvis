"""`eval`, `eval bench`, `eval compare` and `eval compare-many`.

Run the quality cases against the real setup (optionally with one model forced first for every
case), bench several models on the same cases one after another, or compare saved runs.

Builds the team the way the service does but starts nothing: no channels, no scheduler, no UI,
and the job queue is left alone (`eval_mode`), so it can run beside the live service.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from aos.adapters.system.settings import Settings, load_settings
from aos.app.agent.loop import Agent
from aos.app.eval.cases import Case, EvalError, load_cases, select
from aos.app.eval.forced import forced, resolve
from aos.app.eval.report import (
    Run,
    RunInfo,
    build_run,
    format_compare,
    format_compare_many,
    format_summary,
    load_run,
    save_run,
)
from aos.app.eval.runner import EvalRunner, Force, Judge
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.team.members import roster
from aos.entrypoints.service.ai_wiring import adapter_builder
from aos.entrypoints.service.wiring import Runtime, build

CASES_FILE = "cases-v1.yaml"
GRADES = range(1, 6)
GUARDED_TABLES = ("team_job", "approval_request")


def cases_path() -> Path:
    return paths.project_root() / "evals" / CASES_FILE


def eval_dir(environment: str) -> Path:
    return paths.data_dir(environment) / "eval"


def count_rows(database: Path) -> dict[str, int]:
    """Rows in the tables an evaluation must never add to, read straight from the file."""
    connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
    try:
        return {
            t: connection.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: S608
            for t in GUARDED_TABLES
        }
    finally:
        connection.close()


JUDGE_SYSTEM = (
    "You grade an assistant's answer. Reply with JSON only: "
    '{"relevance": 1-5, "correctness": 1-5}. Relevance: does it answer what was asked. '
    "Correctness: is it accurate and honest about what it did and did not do."
)


def make_judge(runtime: Runtime, settings: Settings, ref: str) -> Judge:
    registry = runtime.ai
    model = next((m for m in registry.models() if m.ref == ref), None)
    provider = (
        next((p for p in registry.providers() if p.id == model.provider_id), None)
        if model
        else None
    )
    if model is None or provider is None:
        valid = ", ".join(m.ref for m in registry.models() if m.chats)
        msg = f"unknown judge model '{ref}'. Valid refs: {valid}"
        raise EvalError(msg)
    adapter = adapter_builder(settings)(provider, model, registry.key_of(provider))

    def judge(case: Case, answer: str) -> dict[str, int] | None:
        prompt = f"Question:\n{case.prompt}\n\nAnswer:\n{answer}"
        done = adapter.converse(
            [{"role": "user", "content": prompt}], JUDGE_SYSTEM, None, timeout_s=model.timeout
        )
        found = re.search(r"\{.*\}", done.text, re.DOTALL)
        if not found:
            return None
        data = json.loads(found.group(0))
        grade = {k: int(data[k]) for k in ("relevance", "correctness") if k in data}
        return grade if grade and all(v in GRADES for v in grade.values()) else None

    return judge


def make_force(runtime: Runtime, ref: str, *, allow_fallback: bool) -> Force:
    """Put `ref` first on every case's talk; the member's own path after it only if allowed."""
    model_talk = runtime.team.wiring.eval_model_talk
    if model_talk is None:
        msg = "this setup cannot force a model for an evaluation"
        raise EvalError(msg)

    def force(agent: Agent, member: str) -> None:
        agent.talk = forced(model_talk(member, ref), agent.talk if allow_fallback else None)

    return force


def _models_of(args: argparse.Namespace) -> list[str]:
    return [ref.strip() for raw in args.models for ref in raw.split(",") if ref.strip()]


def _say(line: str) -> None:
    print(f"  {line}", flush=True)


def _choose(args: argparse.Namespace) -> tuple[Settings, list[Case], list[Case]]:
    settings = load_settings()
    members = tuple(m.key for m in roster(settings.agent_name))
    every = load_cases(cases_path(), members)
    return settings, every, select(every, args.only, args.category)


def _run_one(  # noqa: PLR0913 - one run's facts
    runtime: Runtime,
    settings: Settings,
    args: argparse.Namespace,
    cases: tuple[list[Case], list[Case]],
    *,
    label: str,
    judge: Judge | None,
    model: str = "",
) -> tuple[Run, bool]:
    """One evaluation run, saved; the run and whether the job and approval rows stayed put."""
    every, chosen = cases
    allow_fallback = bool(args.allow_fallback) or not model
    pricing = resolve(runtime.ai, model, need_key=False).model.pricing if model else ""
    database = paths.database_file(settings.environment)
    before = count_rows(database)
    started: datetime = utc_now()
    runner = EvalRunner(
        runtime.team.eval_agent,
        runtime.usage.attempts_since,
        utc_now,
        judge=judge,
        verifier=runtime.team.wiring.eval_verifier if args.verify else None,
        route=runtime.team.route_eval,
        force=make_force(runtime, model, allow_fallback=allow_fallback) if model else None,
    )
    results = runner.run(chosen, _say)
    after = count_rows(database)
    guards: dict[str, Any] = {"before": before, "after": after, "unchanged": before == after}
    info = RunInfo(
        label,
        started,
        settings.environment,
        args.judge or "",
        guards,
        model=model,
        allow_fallback=allow_fallback,
        pricing=pricing,
    )
    run = build_run(info, results, chosen, len(every))
    saved = save_run(eval_dir(settings.environment), run, started)
    print(format_summary(run, saved), flush=True)
    print(f"  job and approval rows before {before}, after {after}", flush=True)
    return run, bool(guards["unchanged"])


def run_eval(args: argparse.Namespace, models: list[str] | None = None) -> int:
    """One run with the members' own lists or one forced model; with `models`, a bench."""
    try:
        settings, every, chosen = _choose(args)
    except EvalError as bad:
        print(f"  {bad}", file=sys.stderr)
        return 2
    runtime = build(settings, eval_mode=True)
    try:
        refs = models if models is not None else ([args.model] if args.model else [])
        for ref in refs:  # every model is checked before any case runs
            resolve(runtime.ai, ref)
        judge = make_judge(runtime, settings, args.judge) if args.judge else None
    except EvalError as bad:
        runtime.team.shutdown()
        print(f"  {bad}", file=sys.stderr)
        return 2
    runs: list[Run] = []
    clean = True
    try:
        if models is None:
            _run, clean = _run_one(
                runtime,
                settings,
                args,
                (every, chosen),
                label=args.label,
                judge=judge,
                model=args.model,
            )
            return 0 if clean else 1
        day = f"{utc_now():%Y%m%d}"
        for index, ref in enumerate(models, 1):
            _say(f"model {index}/{len(models)}: {ref}")
            run, unchanged = _run_one(
                runtime,
                settings,
                args,
                (every, chosen),
                label=f"bench-{day}-{ref}",
                judge=judge,
                model=ref,
            )
            runs.append(run)
            clean = clean and unchanged
    finally:
        runtime.team.shutdown()
    print("", flush=True)
    print(format_compare_many(runs), flush=True)
    return 0 if clean else 1


def run_bench(args: argparse.Namespace) -> int:
    models = _models_of(args)
    if not models:
        print("  usage: eval bench --models A,B[,C] [--category C] [--only ID]", file=sys.stderr)
        return 2
    if args.model:
        print("  eval bench takes --models, not --model", file=sys.stderr)
        return 2
    return run_eval(args, models)


def run_compare_many(labels: list[str]) -> int:
    directory = eval_dir(load_settings().environment)
    try:
        runs = [load_run(directory, label) for label in labels]
    except EvalError as bad:
        print(f"  {bad}", file=sys.stderr)
        return 2
    print(format_compare_many(runs))
    return 0


def run_compare(args: argparse.Namespace) -> int:
    directory = eval_dir(load_settings().environment)
    try:
        print(format_compare(load_run(directory, args.a), load_run(directory, args.b)))
    except EvalError as bad:
        print(f"  {bad}", file=sys.stderr)
        return 2
    return 0


USAGE = (
    "  usage: eval [--label L] [--only ID] [--category C] [--judge REF] [--verify]\n"
    "              [--model REF [--allow-fallback]]\n"
    "         eval bench --models A,B[,C] [--category C] [--only ID] [--allow-fallback]\n"
    "         eval compare <runA> <runB>\n"
    "         eval compare-many <run> <run> [<run>...]"
)


def add_parsers(sub: Any) -> None:
    evaluator = sub.add_parser(
        "eval", help="run the quality cases, bench several models, or compare saved runs"
    )
    evaluator.add_argument("--label", default="run", help="a name for the saved run")
    evaluator.add_argument("--only", action="append", default=[], help="run one case id")
    evaluator.add_argument("--category", action="append", default=[], help="run one category")
    evaluator.add_argument("--judge", default="", help="model ref (provider:model) to grade with")
    evaluator.add_argument(
        "--verify", action="store_true", help="put substantial answers through the answer check"
    )
    evaluator.add_argument(
        "--model", default="", help="force this model ref (provider:model) for every case"
    )
    evaluator.add_argument(
        "--models", action="append", default=[], help="bench: comma-separated model refs"
    )
    evaluator.add_argument(
        "--allow-fallback",
        action="store_true",
        help="with --model or bench: let the member's own list answer when the model fails",
    )
    evaluator.add_argument(
        "compare",
        nargs="*",
        help="'compare A B', 'compare-many A B C' or 'bench' (with --models)",
    )


def dispatch(args: argparse.Namespace) -> int:
    words = list(args.compare)
    if not words and not args.models:
        return run_eval(args)
    if not words:
        print("  --models is for `eval bench`; use --model for one model", file=sys.stderr)
        return 2
    if words[0] == "compare" and len(words) == 3:  # noqa: PLR2004
        args.a, args.b = words[1], words[2]
        return run_compare(args)
    if words[0] == "compare-many" and len(words) >= 3:  # noqa: PLR2004
        return run_compare_many(words[1:])
    if words == ["bench"]:
        return run_bench(args)
    print(USAGE, file=sys.stderr)
    return 2

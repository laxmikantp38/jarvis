"""Saving a run, reading it back, printing a summary, and comparing two runs."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from aos.app.eval.cases import Case, EvalError
from aos.app.eval.runner import CaseResult
from aos.domain.team.complexity import Level

Run = dict[str, Any]


def summarize(results: Iterable[CaseResult]) -> dict[str, Any]:
    rows = list(results)

    def block(group: list[CaseResult]) -> dict[str, Any]:
        n = len(group)
        passed = sum(r.passed for r in group)
        graded = [r.judge for r in group if r.judge]
        return {
            "cases": n,
            "passed": passed,
            "pass_rate": round(passed / n, 3) if n else 0.0,
            "errors": sum(r.status == "error" for r in group),
            "fallbacks": sum(r.fallback for r in group),
            "avg_latency_s": round(sum(r.latency_s for r in group) / n, 2) if n else 0.0,
            "input_tokens": sum(r.input_tokens for r in group),
            "output_tokens": sum(r.output_tokens for r in group),
            "trimmed_tokens": sum(r.trimmed_tokens for r in group),
            "judge_relevance": _mean([g["relevance"] for g in graded if "relevance" in g]),
            "judge_correctness": _mean([g["correctness"] for g in graded if "correctness" in g]),
        }

    categories = sorted({r.category for r in rows})
    levels = sorted({r.level for r in rows if r.level})
    return {
        "overall": block(rows),
        "by_category": {c: block([r for r in rows if r.category == c]) for c in categories},
        "by_level": {_level_name(n): block([r for r in rows if r.level == n]) for n in levels},
    }


def _level_name(level: int) -> str:
    try:
        return f"{level} {Level(level).label}"
    except ValueError:
        return str(level)


def _mean(values: list[int]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


@dataclass(frozen=True, slots=True)
class RunInfo:
    label: str
    started: datetime
    environment: str
    judge: str
    guards: dict[str, Any]
    model: str = ""
    """The model forced first for every case (`eval --model`); empty for members' own lists."""
    allow_fallback: bool = True
    pricing: str = ""
    """The forced model's pricing at run time: 'free', 'priced' or 'unpriced'."""


def build_run(info: RunInfo, results: list[CaseResult], cases: list[Case], total_cases: int) -> Run:
    by_id = {c.id: c for c in cases}
    return {
        "label": info.label,
        "environment": info.environment,
        "started_at": info.started.isoformat(),
        "partial": len(cases) < total_cases,
        "judge_model": info.judge,
        "model": info.model,
        "allow_fallback": info.allow_fallback,
        "pricing": info.pricing,
        "guards": info.guards,
        "summary": summarize(results),
        "cases": [
            {**asdict(r), "ground_truth": by_id[r.id].ground_truth if r.id in by_id else ""}
            for r in results
        ],
    }


def _stem(label: str, started: datetime) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-") or "run"
    return f"{started:%Y%m%d-%H%M%S}-{safe}"


def save_run(directory: Path, run: Run, started: datetime) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{_stem(run['label'], started)}.json"
    path.write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load_run(directory: Path, ref: str) -> Run:
    """A run by file path, by file name, or by label (the newest one with that label)."""
    for path in (directory / ref, directory / f"{ref}.json"):
        if path.is_file():
            return _read(path)
    named = sorted(directory.glob("*.json")) if directory.is_dir() else []
    for path in reversed(named):
        try:
            found = _read(path)
        except EvalError:
            continue
        if found.get("label") == ref:
            return found
    explicit = Path(ref)  # a path, only when it looks like one: a bare word is a label
    if explicit.suffix == ".json" and explicit.is_file():
        return _read(explicit)
    msg = f"no saved evaluation run '{ref}' in {directory}"
    raise EvalError(msg)


def _read(path: Path) -> Run:
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as bad:
        msg = f"cannot read the evaluation run {path}: {bad}"
        raise EvalError(msg) from bad
    if not isinstance(run, dict) or "summary" not in run:
        msg = f"{path} is not an evaluation run"
        raise EvalError(msg)
    return run


def _pct(rate: float) -> str:
    return f"{rate * 100:.0f}%"


def format_summary(run: Run, path: Path | None = None) -> str:
    overall = run["summary"]["overall"]
    lines = [
        f"Run '{run['label']}'{' (partial)' if run.get('partial') else ''}"
        + (f" saved to {path}" if path else ""),
        f"  {overall['passed']}/{overall['cases']} passed ({_pct(overall['pass_rate'])}), "
        f"{overall['errors']} errors, {overall['fallbacks']} cases used a fallback",
        f"  avg latency {overall['avg_latency_s']}s, tokens in {overall['input_tokens']}"
        f" out {overall['output_tokens']}",
    ]
    if overall["judge_relevance"] is not None:
        lines.append(
            f"  model grade (separate): relevance {overall['judge_relevance']}, "
            f"correctness {overall['judge_correctness']}"
        )
    checked = [c for c in run["cases"] if c.get("verdict")]
    if checked:
        revised = [c["id"] for c in checked if c.get("revised")]
        lines.append(
            f"  answer check: {len(checked)} cases checked, {len(revised)} revised"
            + (f" ({', '.join(revised)})" if revised else "")
        )
    lines += [
        "",
        f"  {'category':<24}{'pass':>10}{'rate':>7}{'err':>5}{'lat s':>8}"
        f"{'tok in':>9}{'tok out':>9}",
    ]
    for name, row in run["summary"]["by_category"].items():
        lines.append(
            f"  {name:<24}{row['passed']:>4}/{row['cases']:<5}{_pct(row['pass_rate']):>7}"
            f"{row['errors']:>5}{row['avg_latency_s']:>8}{row['input_tokens']:>9}"
            f"{row['output_tokens']:>9}"
        )
    by_level = run["summary"].get("by_level") or {}  # older runs have none
    if by_level:
        lines += ["", f"  {'level':<24}{'pass':>10}{'rate':>7}{'err':>5}{'lat s':>8}"]
        for name, row in by_level.items():
            lines.append(
                f"  {name:<24}{row['passed']:>4}/{row['cases']:<5}{_pct(row['pass_rate']):>7}"
                f"{row['errors']:>5}{row['avg_latency_s']:>8}"
            )
    failed = [c for c in run["cases"] if not c["passed"]]
    if failed:
        lines += ["", "  Failed cases:"]
        for case in failed:
            why = "; ".join(
                f"{k['name']}: {k['detail']}" for k in case["checks"] if not k["passed"]
            )
            lines.append(f"    {case['id']}  {why}")
    return "\n".join(lines)


def _tokens(row: dict[str, Any]) -> int:
    return int(row["input_tokens"]) + int(row["output_tokens"])


def _mark(case: dict[str, Any]) -> str:
    return "pass" if case["passed"] else "FAIL"


def _delta(new: float, old: float, unit: str = "") -> str:
    return f"{new - old:+.2f}{unit}"


def format_compare(a: Run, b: Run) -> str:
    sa, sb = a["summary"], b["summary"]
    lines = [f"Compare '{a['label']}' (A) with '{b['label']}' (B)"]
    if a.get("partial") or b.get("partial"):
        lines.append("  note: at least one run is partial; only shared cases are compared")
    shared = {c["id"] for c in a["cases"]} & {c["id"] for c in b["cases"]}
    ca = {c["id"]: c for c in a["cases"] if c["id"] in shared}
    cb = {c["id"]: c for c in b["cases"] if c["id"] in shared}
    lines += [
        "",
        f"  {'category':<24}{'A pass':>8}{'B pass':>8}{'delta':>8}{'lat A':>8}{'lat B':>8}"
        f"{'tok A':>9}{'tok B':>9}",
    ]
    for name in sorted(set(sa["by_category"]) | set(sb["by_category"])):
        ra, rb = sa["by_category"].get(name), sb["by_category"].get(name)
        if ra is None or rb is None:
            lines.append(f"  {name:<24}{'(only in ' + ('B' if ra is None else 'A') + ')':>16}")
            continue
        lines.append(
            f"  {name:<24}{_pct(ra['pass_rate']):>8}{_pct(rb['pass_rate']):>8}"
            f"{(rb['pass_rate'] - ra['pass_rate']) * 100:>+7.0f}%"
            f"{ra['avg_latency_s']:>8}{rb['avg_latency_s']:>8}"
            f"{ra['input_tokens'] + ra['output_tokens']:>9}"
            f"{rb['input_tokens'] + rb['output_tokens']:>9}"
        )
    oa, ob = sa["overall"], sb["overall"]
    lines += [
        "",
        f"  overall pass rate  {_pct(oa['pass_rate'])} -> {_pct(ob['pass_rate'])}",
        f"  avg latency        {oa['avg_latency_s']}s -> {ob['avg_latency_s']}s "
        f"({_delta(ob['avg_latency_s'], oa['avg_latency_s'], 's')})",
        f"  tokens (in+out)    {_tokens(oa)} -> {_tokens(ob)} ({_tokens(ob) - _tokens(oa):+d})",
    ]
    fixed = sorted(i for i in shared if not ca[i]["passed"] and cb[i]["passed"])
    broke = sorted(i for i in shared if ca[i]["passed"] and not cb[i]["passed"])
    lines += ["", f"  Now passing ({len(fixed)}): {', '.join(fixed) or 'none'}"]
    lines.append(f"  Now failing ({len(broke)}): {', '.join(broke) or 'none'}")
    lines += ["", f"  {'case':<28}{'A':>6}{'B':>6}{'lat A':>8}{'lat B':>8}{'tok A':>8}{'tok B':>8}"]
    for ident in sorted(shared):
        x, y = ca[ident], cb[ident]
        lines.append(
            f"  {ident:<28}{_mark(x):>6}{_mark(y):>6}"
            f"{x['latency_s']:>8}{y['latency_s']:>8}{_tokens(x):>8}{_tokens(y):>8}"
        )
    return "\n".join(lines)


# --- several runs side by side -------------------------------------------------------


def list_runs(directory: Path) -> list[dict[str, Any]]:
    """Every saved run, newest first: label, model, when, size and the overall pass rate."""
    found: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json"), reverse=True) if directory.is_dir() else []:
        try:
            run = _read(path)
        except EvalError:
            continue
        overall = run["summary"].get("overall", {})
        found.append(
            {
                "label": run.get("label", ""),
                "file": path.name,
                "model": run.get("model", ""),
                "started_at": run.get("started_at", ""),
                "partial": bool(run.get("partial")),
                "cases": overall.get("cases", 0),
                "pass_rate": overall.get("pass_rate", 0.0),
            }
        )
    return found


def _tools_ok(case: dict[str, Any]) -> bool | None:
    """Whether the case's expected tools all succeeded; older runs read the tool check."""
    if "tools_ok" in case:
        return case["tools_ok"]  # type: ignore[no-any-return]
    check = next((c for c in case.get("checks", []) if c.get("name") == "expected_tools"), None)
    return None if check is None else bool(check.get("passed"))


def _cost_label(cost: float | None, unpriced: int) -> str:
    if cost is None or unpriced:
        return "unpriced"
    return "free" if cost == 0 else f"${cost:.4f}"


def bench_stats(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Pass rate, latency, tokens, cost, tool reliability and errors for a group of cases."""
    n = len(cases)
    passed = sum(bool(c.get("passed")) for c in cases)
    costs = [c.get("cost_usd") for c in cases]
    unpriced = sum(x is None for x in costs)
    cost = round(sum(x for x in costs if x is not None), 6) if n and not unpriced else None
    tooled = [ok for ok in (_tools_ok(c) for c in cases) if ok is not None]
    tokens_in = sum(int(c.get("input_tokens", 0)) for c in cases)
    tokens_out = sum(int(c.get("output_tokens", 0)) for c in cases)
    return {
        "cases": n,
        "passed": passed,
        "pass_rate": round(passed / n, 3) if n else 0.0,
        "avg_latency_s": round(sum(float(c.get("latency_s", 0)) for c in cases) / n, 2)
        if n
        else 0.0,
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,
        "tokens": tokens_in + tokens_out,
        "cost_usd": cost,
        "cost": _cost_label(cost, unpriced),
        "tool_cases": len(tooled),
        "tool_ok": sum(tooled),
        "tool_rate": round(sum(tooled) / len(tooled), 3) if tooled else None,
        "errors": sum(c.get("status") == "error" for c in cases),
        "fallbacks": sum(bool(c.get("fallback")) for c in cases),
    }


def compare_many(runs: list[Run]) -> dict[str, Any]:
    """The same numbers for each run, overall and per category, in the order given."""
    categories = sorted({c["category"] for run in runs for c in run["cases"]})

    def of(run: Run, category: str | None) -> dict[str, Any] | None:
        group = [c for c in run["cases"] if category is None or c["category"] == category]
        return bench_stats(group) if group else None

    return {
        "runs": [
            {
                "label": run.get("label", ""),
                "model": run.get("model", ""),
                "started_at": run.get("started_at", ""),
                "partial": bool(run.get("partial")),
                "allow_fallback": run.get("allow_fallback", True),
            }
            for run in runs
        ],
        "overall": [of(run, None) for run in runs],
        "by_category": {name: [of(run, name) for run in runs] for name in categories},
    }


def _bench_row(name: str, stats: dict[str, Any] | None) -> str:
    if stats is None:
        return f"    {name:<34}{'(no cases)':>12}"
    tools = f"{stats['tool_ok']}/{stats['tool_cases']}" if stats["tool_cases"] else "-"
    return (
        f"    {name:<34}{stats['passed']:>4}/{stats['cases']:<4}{_pct(stats['pass_rate']):>6}"
        f"{stats['avg_latency_s']:>8}{stats['tokens']:>9}{stats['cost']:>12}"
        f"{tools:>8}{stats['errors']:>5}"
    )


def format_compare_many(runs: list[Run]) -> str:
    data = compare_many(runs)
    names = [r["model"] or r["label"] for r in data["runs"]]
    header = (
        f"    {'run':<34}{'pass':>9}{'rate':>6}{'lat s':>8}{'tokens':>9}{'cost':>12}"
        f"{'tools':>8}{'err':>5}"
    )
    lines = [f"Compare {len(runs)} runs: " + ", ".join(f"'{r['label']}'" for r in data["runs"])]
    if any(r["partial"] for r in data["runs"]):
        lines.append("  note: partial runs compare only the cases they ran")
    lines += ["", "  overall", header]
    lines += [_bench_row(n, s) for n, s in zip(names, data["overall"], strict=True)]
    for category, row in data["by_category"].items():
        lines += ["", f"  {category}", header]
        lines += [_bench_row(n, s) for n, s in zip(names, row, strict=True)]
    lines += [
        "",
        "  tools: cases with expected tools where every one was called and succeeded.",
        "  cost: estimated from the models' prices per million tokens.",
    ]
    return "\n".join(lines)

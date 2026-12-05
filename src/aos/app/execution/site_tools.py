"""The CTO's site tools: audit a live store site, and compare the last two audits.

Read-only towards the site; the only write is the audit file, saved under the
site's workspace so a later audit can be compared with it. The workspace comes
from the site's host (ghumr.in is ghumr) or, for a host nobody mapped, from the
job's project. A job never audits another workspace's site, a member only
audits sites of workspaces they work in, and the personal workspace is never
audited at all.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from aos.domain.team.members import PERSONAL
from aos.domain.work.project import resolve_key
from aos.ports.execution import ToolResult
from aos.ports.web import AuditFailed, AuditStore, SiteAuditor

Scope = Callable[[], tuple[str, str]]
"""() -> (the running job's project or empty, the running job's member or empty)."""
MayWork = Callable[[str, str], bool]

HOSTS = {"ghumr.in": "ghumr", "bazaar.ghumr.in": "bazaar", "railzy.in": "railzy"}
DEFAULT_PAGES = 10
MAX_PAGES = 20
TOP = 10
# (summary key, True when a lower number is better)
METRICS = (
    ("pages_measured", False), ("avg_response_ms", True), ("max_response_ms", True),
    ("avg_html_kb", True), ("missing_title", True), ("missing_description", True),
    ("missing_canonical", True), ("missing_h1", True), ("multiple_h1", True),
    ("missing_open_graph", True), ("missing_viewport", True), ("noindex_pages", True),
    ("product_pages_without_product_jsonld", True), ("images_without_alt", True),
    ("images_without_size", True), ("images_next_gen", False), ("heavy_images", True),
    ("broken_links", True), ("mixed_content", True), ("blocking_scripts", True),
    ("sitemap_urls", False),
)  # fmt: skip
FLAGS = ("robots_txt", "sitemap_xml", "home_organization_jsonld")


def _bare(host: str) -> str:
    host = host.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


@dataclass(frozen=True)
class SiteAudit:
    auditor: SiteAuditor
    store: AuditStore
    scope: Scope
    may_work: MayWork
    hosts: Callable[[], dict[str, str]] = lambda: {}
    """Extra host -> workspace pairs (from each workspace's site), on top of `HOSTS`."""

    @property
    def name(self) -> str:
        return "site.audit"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        url = inputs.get("url", "").strip()
        if url and "://" not in url:
            url = f"https://{url}"
        host = urlsplit(url).hostname or ""
        if urlsplit(url).scheme not in {"http", "https"} or not host:
            return _failed("give the site's URL, e.g. https://ghumr.in", "inputs")
        pages = _pages(inputs.get("pages", ""))
        workspace, refusal = self._workspace(host)
        if refusal:
            return _failed(refusal, "scope")
        try:
            audit = self.auditor.audit(url, pages)
        except AuditFailed as failure:
            return _failed(str(failure), "fetch")
        summary = audit.get("summary")
        if isinstance(summary, dict):
            summary["workspace"] = workspace
        saved = self.store.save(workspace, audit)
        return ToolResult(
            ok=True,
            outputs={
                "status": "done",
                "workspace": workspace,
                "saved": str(saved),
                "summary": json.dumps(_compact(summary), separators=(",", ":")),
                "pages": _table(audit.get("pages")),
                "findings": _findings(audit.get("findings")),
            },
            landed=(f"audit saved to {saved}",),
        )

    def _workspace(self, host: str) -> tuple[str, str]:
        """(workspace, why not) for auditing `host` from the running job."""
        project, member = self.scope()
        own = resolve_key(project) if project else ""
        known = {_bare(h): w for h, w in {**HOSTS, **self.hosts()}.items() if h}
        workspace = known.get(_bare(host), "") or own
        if not workspace:
            return "", (
                f"{host} is not one of the business sites; run this from a job of the "
                "business it belongs to"
            )
        if workspace in PERSONAL:
            return "", "the personal workspace is never audited"
        if own and own != workspace:
            return "", f"this job belongs to {own}; {host} is the {workspace} site"
        if member and not self.may_work(member, workspace):
            return "", f"{member} does not work in {workspace}"
        return workspace, ""


@dataclass(frozen=True)
class SiteCompare:
    store: AuditStore
    scope: Scope
    may_work: MayWork

    @property
    def name(self) -> str:
        return "site.compare"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        workspace = resolve_key(inputs.get("workspace", ""))
        project, member = self.scope()
        if not workspace:
            return _failed("name the workspace, e.g. ghumr", "inputs")
        if workspace in PERSONAL:
            return _failed("the personal workspace has no site audits", "scope")
        if project and resolve_key(project) != workspace:
            return _failed(f"this job belongs to {resolve_key(project)}", "scope")
        if member and not self.may_work(member, workspace):
            return _failed(f"{member} does not work in {workspace}", "scope")
        found = self.store.latest(workspace, 2)
        if len(found) < 2:  # noqa: PLR2004
            return ToolResult(
                ok=True,
                outputs={
                    "status": "done",
                    "workspace": workspace,
                    "result": "nothing to compare yet"
                    + ("" if found else ": no audit saved for this workspace"),
                },
            )
        (new_path, new), (old_path, old) = found
        better, worse, same, unknown = compare(old, new)
        return ToolResult(
            ok=True,
            outputs={
                "status": "done",
                "workspace": workspace,
                "older": old_path.name,
                "newer": new_path.name,
                "better": "\n".join(better) or "nothing",
                "worse": "\n".join(worse) or "nothing",
                "unchanged": ", ".join(same) or "nothing",
                "unknown": "\n".join(unknown) or "nothing",
            },
        )


def compare(old: dict[str, object], new: dict[str, object]) -> tuple[list[str], ...]:
    """(better, worse, unchanged, unknown) between two saved audits, metric by metric."""
    before, after = _summary(old), _summary(new)
    better: list[str] = []
    worse: list[str] = []
    same: list[str] = []
    unknown: list[str] = []
    for key, lower_is_better in METRICS:
        a, b = before.get(key), after.get(key)
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            if a != b:
                unknown.append(f"{key}: {_cell(a)} -> {_cell(b)}")
            continue
        if a == b:
            same.append(key)
            continue
        line = f"{key}: {a} -> {b}"
        (better if (b < a) == lower_is_better else worse).append(line)
    for key in FLAGS:
        a, b = before.get(key), after.get(key)
        if a is b or a is None or b is None:
            continue
        (better if b else worse).append(f"{key}: {a} -> {b}")
    gone, new_broken = _broken_diff(old, new)
    better.extend(f"fixed link {u}" for u in gone)
    worse.extend(f"new broken link {u}" for u in new_broken)
    return better, worse, same, unknown


def _broken_diff(old: dict[str, object], new: dict[str, object]) -> tuple[list[str], list[str]]:
    def urls(audit: dict[str, object]) -> set[str]:
        rows = audit.get("broken_links")
        return (
            {str(r.get("url")) for r in rows if isinstance(r, dict)}
            if isinstance(rows, list)
            else set()
        )

    before, after = urls(old), urls(new)
    return sorted(before - after), sorted(after - before)


def _summary(audit: dict[str, object]) -> dict[str, object]:
    found = audit.get("summary")
    return found if isinstance(found, dict) else {}


def _pages(raw: str) -> int:
    try:
        return max(1, min(MAX_PAGES, int(raw)))
    except ValueError:
        return DEFAULT_PAGES


def _failed(reason: str, stage: str) -> ToolResult:
    return ToolResult(
        ok=False, error=reason, stage=stage, outputs={"status": "failed", "reason": reason}
    )


def _compact(summary: object) -> dict[str, object]:
    if not isinstance(summary, dict):
        return {}
    return {k: v for k, v in summary.items() if v not in ([], "", None) or k.endswith("_xml")}


def _cell(value: object) -> str:
    return "?" if value is None else str(value)


def _table(pages: object) -> str:
    """One line per page; '?' is a value the audit could not measure."""
    if not isinstance(pages, list):
        return ""
    lines = ["kind | url | status | ms | KB | title | desc | h1 | jsonld | img (no alt/heavy)"]
    for p in pages:
        if not isinstance(p, dict):
            continue
        kb = round(p["bytes"] / 1024) if isinstance(p.get("bytes"), int) else None
        heavy = len(p.get("heavy_images") or []) if p.get("img_checked") else None
        lines.append(
            " | ".join(
                (
                    _cell(p.get("kind")), urlsplit(str(p.get("url"))).path or "/",
                    _cell(p.get("status") or p.get("error")), _cell(p.get("ms")), _cell(kb),
                    _cell(p.get("title_len")), _cell(p.get("description_len")),
                    _cell(p.get("h1")), ",".join(p.get("jsonld") or []) or "-",
                    f"{_cell(p.get('images'))} ({_cell(p.get('img_no_alt'))} / {_cell(heavy)})",
                )
            )
        )  # fmt: skip
    return "\n".join(lines)


def _findings(rows: object) -> str:
    if not isinstance(rows, list) or not rows:
        return "no findings from the measured values"
    lines = [
        f"P{r.get('priority')} [{r.get('area')}] {r.get('page')} | evidence: {r.get('evidence')} "
        f"| do: {r.get('recommendation')} | benefit: {r.get('benefit')} | risk: {r.get('risk')} "
        f"| effort: {r.get('effort')}"
        for r in rows[:TOP]
        if isinstance(r, dict)
    ]
    if len(rows) > TOP:
        lines.append(f"... {len(rows) - TOP} more in the saved audit file")
    return "\n".join(lines)

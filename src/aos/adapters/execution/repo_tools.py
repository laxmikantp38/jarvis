"""The code repositories: read, search, change on a branch, and propose.

Repositories are named, not pathed, so the model asks for "ghumr" and never
gets to point git at an arbitrary folder. Reads are confined to the named
repository's root.

The one rule kept here rather than left to the executor: nothing is ever
committed or pushed to main or master. Work lands on a branch and reaches main
through a pull request someone reads - the same way it would for a colleague.

Git and gh run with prompts disabled. Nobody is at the terminal to type a
password, so a missing credential must fail with its message, not hang.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from aos.adapters.execution.filesystem import MAX_BYTES, MAX_ENTRIES, Confined
from aos.adapters.execution.system_tools import (
    MAX_OUTPUT_CHARS,
    run_process,
    trimmed,
    with_env,
)
from aos.ports.execution import ToolResult

GIT_TIMEOUT_SECONDS = 120
# A full Next.js build with typecheck takes minutes on this machine.
RUN_TIMEOUT_SECONDS = 900
PROTECTED_BRANCHES = frozenset({"main", "master"})
_SCRIPT_NAME = re.compile(r"^[A-Za-z0-9:_.\-]+$")
_ENV = with_env(GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", GIT_PAGER="", PAGER="")


def _git(root: Path, *args: str, timeout: int = GIT_TIMEOUT_SECONDS) -> ToolResult:
    return run_process(["git", "-C", str(root), *args], timeout=timeout, env=_ENV)


def _gh(root: Path, *args: str) -> ToolResult:
    result = run_process(["gh", *args], timeout=GIT_TIMEOUT_SECONDS, cwd=root, env=_ENV)
    if result.stage == "spawn":
        return ToolResult(ok=False, error="the GitHub CLI (gh) is not installed", stage="spawn")
    return result


def _out(result: ToolResult) -> str:
    return result.outputs.get("stdout", "").strip()


@dataclass(frozen=True)
class _RepoTool:
    repos: dict[str, Path]

    def _root(self, inputs: dict[str, str]) -> Path | ToolResult:
        name = inputs.get("repo", "").strip().lower()
        root = self.repos.get(name)
        if root is None:
            known = ", ".join(sorted(self.repos)) or "none configured"
            return ToolResult(
                ok=False, error=f"unknown repo {name!r}; known: {known}", stage="repo"
            )
        if not (root / ".git").exists():
            return ToolResult(ok=False, error=f"{root} is not a git repository", stage="repo")
        return root.resolve()


def _branch_refusal(branch: str) -> ToolResult | None:
    if not branch:
        return ToolResult(ok=False, error="no branch given", stage="inputs")
    if branch.lower() in PROTECTED_BRANCHES:
        return ToolResult(
            ok=False, error=f"never on {branch}; use a feature branch", stage="refused"
        )
    return None


@dataclass(frozen=True)
class RepoStatus(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.status"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
        if not branch.ok:
            return branch
        counts = _git(root, "rev-list", "--left-right", "--count", "@{upstream}...HEAD")
        if counts.ok:
            behind, ahead = _out(counts).split()
            # Against the last fetch; fetching would be a network call nobody asked for.
            tracking = f"{ahead} ahead, {behind} behind upstream (as of last fetch)"
        else:
            tracking = "no upstream branch"
        changes = _git(root, "status", "--short")
        commits = _git(root, "log", "--oneline", "-10")
        return ToolResult(
            ok=True,
            outputs={
                "repo": str(root),
                "branch": _out(branch),
                "tracking": tracking,
                "changes": _out(changes) or "clean",
                "recent_commits": _out(commits) or "no commits",
            },
        )


@dataclass(frozen=True)
class RepoRead(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.read"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        try:
            path = Confined((root,)).resolve(inputs.get("path", "").strip() or ".")
        except PermissionError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="confinement")

        if path.is_dir():
            entries = sorted(
                f"{child.name}/" if child.is_dir() else child.name
                for child in list(path.iterdir())[:MAX_ENTRIES]
                if child.name != ".git"
            )
            return ToolResult(ok=True, outputs={"path": str(path), "entries": "\n".join(entries)})
        if not path.is_file():
            return ToolResult(ok=False, error=f"{path} does not exist", stage="open")
        if path.stat().st_size > MAX_BYTES:
            return ToolResult(
                ok=False, error=f"{path.name} is over {MAX_BYTES} bytes", stage="open"
            )
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as failure:
            return ToolResult(ok=False, error=str(failure), stage="read")
        return ToolResult(ok=True, outputs={"path": str(path), "content": trimmed(content)})


@dataclass(frozen=True)
class RepoSearch(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.search"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        pattern = inputs.get("pattern", "")
        if not pattern.strip():
            return ToolResult(ok=False, error="no pattern given", stage="inputs")
        found = _git(root, "grep", "-n", "-I", "--max-count", "5", "-e", pattern)
        # git grep exits 1 for "no matches", which is an answer, not a failure.
        if not found.ok and found.outputs.get("exit") == "1" and not found.outputs.get("stderr"):
            return ToolResult(ok=True, outputs={"matches": "no matches"})
        if not found.ok:
            return found
        return ToolResult(ok=True, outputs={"matches": _out(found)})


@dataclass(frozen=True)
class RepoDiff(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.diff"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        stat = _git(root, "diff", "HEAD", "--stat")
        if not stat.ok:
            return stat
        diff = _git(root, "diff", "HEAD")
        # A new file is invisible to diff until added, and is often the whole change.
        untracked = _git(root, "ls-files", "--others", "--exclude-standard")
        return ToolResult(
            ok=True,
            outputs={
                "stat": _out(stat) or "no changes to tracked files",
                "diff": _out(diff),
                "untracked": _out(untracked) or "none",
            },
        )


@dataclass(frozen=True)
class RepoCommit(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.branch_and_commit"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        branch = inputs.get("branch", "").strip()
        message = inputs.get("message", "").strip()
        refusal = _branch_refusal(branch)
        if refusal is not None:
            return refusal
        if not message:
            return ToolResult(ok=False, error="no commit message given", stage="inputs")
        valid = _git(root, "check-ref-format", "--branch", branch)
        if not valid.ok:
            return ToolResult(
                ok=False, error=f"{branch!r} is not a valid branch name", stage="inputs"
            )
        if not _out(_git(root, "status", "--porcelain")):
            return ToolResult(ok=False, error="nothing to commit", stage="refused")

        switched = _onto(root, branch)
        if not switched.ok:
            return switched
        for step in (("add", "-A"), ("commit", "-m", message)):
            done = _git(root, *step, timeout=RUN_TIMEOUT_SECONDS)  # hooks may lint
            if not done.ok:
                return ToolResult(
                    ok=False, outputs=done.outputs, error=done.error, stage=f"git {step[0]}"
                )
        sha = _out(_git(root, "rev-parse", "--short", "HEAD"))
        return ToolResult(
            ok=True,
            outputs={"branch": branch, "sha": sha},
            landed=(f"committed {sha} on {branch}",),
        )


def _onto(root: Path, branch: str) -> ToolResult:
    """Uncommitted changes travel with the switch, so work done on main moves off it."""
    current = _out(_git(root, "rev-parse", "--abbrev-ref", "HEAD"))
    if current == branch:
        return ToolResult(ok=True)
    exists = _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").ok
    switched = _git(root, "switch", branch) if exists else _git(root, "switch", "-c", branch)
    if not switched.ok:
        return ToolResult(ok=False, outputs=switched.outputs, error=switched.error, stage="switch")
    return switched


@dataclass(frozen=True)
class RepoPush(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.push"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        branch = inputs.get("branch", "").strip()
        refusal = _branch_refusal(branch)
        if refusal is not None:
            return refusal
        pushed = _git(root, "push", "-u", "origin", branch)
        if not pushed.ok:
            return pushed
        # git reports progress on stderr even when it succeeds.
        detail = pushed.outputs.get("stderr", "").strip()
        return ToolResult(
            ok=True, outputs={"branch": branch, "detail": detail}, landed=(f"pushed {branch}",)
        )


@dataclass(frozen=True)
class RepoPullRequest(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.pull_request"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        branch = inputs.get("branch", "").strip()
        title = inputs.get("title", "").strip()
        refusal = _branch_refusal(branch)
        if refusal is not None:
            return refusal
        if not title:
            return ToolResult(ok=False, error="no title given", stage="inputs")
        body = inputs.get("body", "")
        created = _gh(root, "pr", "create", "--head", branch, "--title", title, "--body", body)
        if not created.ok:
            return created
        url = _out(created).splitlines()[-1] if _out(created) else ""
        return ToolResult(ok=True, outputs={"url": url}, landed=(f"opened pull request {url}",))


@dataclass(frozen=True)
class RepoIssue(_RepoTool):
    @property
    def name(self) -> str:
        return "repo.issue"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        title = inputs.get("title", "").strip()
        if not title:
            return ToolResult(ok=False, error="no title given", stage="inputs")
        body = inputs.get("body", "")
        created = _gh(root, "issue", "create", "--title", title, "--body", body)
        if not created.ok:
            return created
        url = _out(created).splitlines()[-1] if _out(created) else ""
        return ToolResult(ok=True, outputs={"url": url}, landed=(f"opened issue {url}",))


@dataclass(frozen=True)
class RepoRun(_RepoTool):
    """Only scripts package.json declares, so "script" can never be a command."""

    @property
    def name(self) -> str:
        return "repo.run"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        root = self._root(inputs)
        if isinstance(root, ToolResult):
            return root
        script = inputs.get("script", "").strip()
        scripts = _scripts(root)
        if script not in scripts or not _SCRIPT_NAME.match(script):
            known = ", ".join(sorted(scripts)) or "none"
            return ToolResult(
                ok=False,
                error=f"no script {script!r} in package.json; has: {known}",
                stage="inputs",
            )
        npm = shutil.which("npm")
        if npm is None:
            return ToolResult(ok=False, error="npm is not on PATH", stage="spawn")
        # Build output ends with the part that matters, so keep the tail.
        ran = run_process(
            [npm, "run", script], timeout=RUN_TIMEOUT_SECONDS, cwd=root, env=_ENV, tail=True
        )
        combined = (ran.outputs.get("stdout", "") + "\n" + ran.outputs.get("stderr", "")).strip()
        outputs = {
            "script": script,
            "exit": ran.outputs.get("exit", ""),
            "output": trimmed(combined, MAX_OUTPUT_CHARS, tail=True),
        }
        return ToolResult(ok=ran.ok, outputs=outputs, error=ran.error, stage=ran.stage)


def _scripts(root: Path) -> dict[str, str]:
    try:
        manifest = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    scripts = manifest.get("scripts") if isinstance(manifest, dict) else None
    return {str(k): str(v) for k, v in scripts.items()} if isinstance(scripts, dict) else {}


READ_TIMEOUT_SECONDS = 20
SHOWN_CHANGES = 12
STATUS_LIMIT = 50_000_000
"""Characters of `git status` read before counting: far more than any real tree."""


def _changes(raw: str) -> list[dict[str, str]]:
    """Entries of `git status --porcelain -z`: "XY path", and a rename also names its old path."""
    parts = raw.split("\0")
    found: list[dict[str, str]] = []
    index = 0
    while index < len(parts):
        entry = parts[index]
        index += 1
        if len(entry) < 4:  # noqa: PLR2004 - "XY " and at least one character of path
            continue
        state = entry[:2]
        if "R" in state or "C" in state:
            index += 1  # the original path of a rename or copy
        found.append({"state": state.strip() or "?", "path": entry[3:]})
    return found


def read_state(root: Path, commits: int = 8) -> dict[str, object]:
    """Branch, uncommitted changes, recent commits and scripts of one repository.

    Read-only (symbolic-ref, status, log), each with a short timeout: this feeds a page
    that is opened often, and a stuck repository must not hang it. A missing or broken
    repository, or a status git could not read, comes back as `{"error": ...}` rather than
    as a clean tree.
    """
    if not (root / ".git").exists():
        return {"error": f"{root} is not a git repository"}
    # symbolic-ref also names the branch of a repository with no commit yet.
    branch = _git(root, "symbolic-ref", "--short", "HEAD", timeout=READ_TIMEOUT_SECONDS)
    name = _out(branch) if branch.ok else "(detached)"
    status = run_process(
        ["git", "-C", str(root), "status", "--porcelain", "-z"],
        timeout=READ_TIMEOUT_SECONDS,
        env=_ENV,
        limit=STATUS_LIMIT,
    )
    if not status.ok:
        return {"error": f"git could not read the changes: {status.error or 'no answer'}"}
    changes = _changes(status.outputs.get("stdout", ""))
    log = _git(
        root,
        "log",
        f"-n{commits}",
        "--format=%h%x1f%an%x1f%aI%x1f%s",
        timeout=READ_TIMEOUT_SECONDS,
    )
    found = []
    for line in (_out(log) if log.ok else "").splitlines():  # no commit yet: log fails
        parts = line.split("\x1f")
        if len(parts) == 4:  # noqa: PLR2004 - hash, author, date, subject
            found.append(
                {"hash": parts[0], "author": parts[1], "at": parts[2], "subject": parts[3]}
            )
    return {
        "branch": name,
        "changes_total": len(changes),
        "changes": changes[:SHOWN_CHANGES],
        "commits": found,
        "scripts": sorted(_scripts(root)),
    }

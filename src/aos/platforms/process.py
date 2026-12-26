"""Running a helper program: one runner for every system, and for the tools built on it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from aos.ports.execution import ToolResult

SHORT_TIMEOUT_SECONDS = 30
MAX_OUTPUT_CHARS = 20_000
MAX_ERROR_CHARS = 2_000

if sys.platform == "win32":
    # A service started without a console would otherwise flash a window for
    # every PowerShell call.
    NO_WINDOW = subprocess.CREATE_NO_WINDOW
else:
    NO_WINDOW = 0


def trimmed(text: str, limit: int = MAX_OUTPUT_CHARS, *, tail: bool = False) -> str:
    if len(text) <= limit:
        return text
    if tail:
        return f"... trimmed, {len(text)} chars total\n" + text[-limit:]
    return text[:limit] + f"\n... trimmed, {len(text)} chars total"


def run_process(  # noqa: PLR0913 - one runner, with keyword-only knobs
    args: list[str],
    *,
    timeout: int,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    tail: bool = False,
    limit: int = MAX_OUTPUT_CHARS,
    stdin: str | None = None,
) -> ToolResult:
    """Run to completion; a non-zero exit is a failed result, never an exception.

    `tail` keeps the end of long output instead of the start, for builds and
    tests whose verdict is the last thing they print. `limit` raises the cut for a
    caller that counts what it reads and must not count a trimmed answer.
    """
    # Nothing can answer a prompt, so a prompt must fail rather than hang.
    feed: dict[str, object] = {"stdin": subprocess.DEVNULL} if stdin is None else {"input": stdin}
    try:
        finished = subprocess.run(  # type: ignore[call-overload]  # noqa: S603 - list args, no shell
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=cwd,
            env=env,
            check=False,
            creationflags=NO_WINDOW,
            **feed,
        )
    except subprocess.TimeoutExpired:
        return ToolResult(
            ok=False, error=f"still running after {timeout}s, so I stopped it", stage="timeout"
        )
    except OSError as failure:
        return ToolResult(ok=False, error=f"could not start {args[0]}: {failure}", stage="spawn")

    out = trimmed(finished.stdout or "", limit, tail=tail)
    err = trimmed(finished.stderr or "", tail=tail)
    outputs = {"stdout": out, "stderr": err, "exit": str(finished.returncode)}
    if finished.returncode != 0:
        detail = trimmed((err or out or "no output").strip(), MAX_ERROR_CHARS, tail=tail)
        return ToolResult(
            ok=False, outputs=outputs, error=f"exit {finished.returncode}: {detail}", stage="run"
        )
    return ToolResult(ok=True, outputs=outputs)


def with_env(**values: str) -> dict[str, str]:
    """User text reaches a script through the environment, never spliced into code."""
    return {**os.environ, **values}

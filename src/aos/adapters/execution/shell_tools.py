"""Writing files, and running commands.

These are the two that make the difference between an agent that advises and
one that works. They are also the two that can do real damage, which is why
the write is confined to configured roots and the shell is L3 and ships
disabled.

Neither decides whether it is allowed to run. The executor does that before
either is called, so the confinement here is a second wall rather than the
only one.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from aos.adapters.execution.filesystem import Confined
from aos.ports.execution import ToolResult

log = logging.getLogger(__name__)

# Long enough for a test run, short enough that nothing hangs the tick loop.
COMMAND_TIMEOUT_SECONDS = 180
MAX_OUTPUT_CHARS = 20_000


@dataclass(frozen=True)
class WriteFile:
    roots: tuple[Path, ...]

    @property
    def name(self) -> str:
        return "files.write"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            path = Confined(self.roots).resolve(inputs["path"])
        except KeyError:
            return ToolResult(ok=False, error="no path given", stage="inputs")
        except PermissionError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="confinement")

        content = inputs.get("content", "")
        existed = path.exists()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as failure:
            return ToolResult(ok=False, error=str(failure), stage="write")

        verb = "overwrote" if existed else "created"
        return ToolResult(
            ok=True,
            outputs={"path": str(path), "bytes": str(len(content.encode()))},
            landed=(f"{verb} {path.name}",),
        )


@dataclass(frozen=True)
class RunCommand:
    """L3 and disabled by default. Nothing reaches here without explicit approval."""

    cwd: Path

    @property
    def name(self) -> str:
        return "shell.run"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        command = inputs.get("command", "").strip()
        if not command:
            return ToolResult(ok=False, error="no command given", stage="inputs")

        log.warning("running shell command: %s", command[:120])
        try:
            finished = subprocess.run(  # noqa: S602 - L3, disabled, approved per call
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=COMMAND_TIMEOUT_SECONDS,
                cwd=self.cwd,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                ok=False,
                error=f"still running after {COMMAND_TIMEOUT_SECONDS}s, so I stopped it",
                stage="timeout",
            )
        except OSError as failure:
            return ToolResult(ok=False, error=str(failure), stage="spawn")

        out = _trimmed(finished.stdout)
        err = _trimmed(finished.stderr)
        if finished.returncode != 0:
            return ToolResult(
                ok=False,
                outputs={"stdout": out, "stderr": err},
                error=f"exit {finished.returncode}: {err or out or 'no output'}",
                stage="run",
            )
        return ToolResult(ok=True, outputs={"stdout": out, "stderr": err})


def _trimmed(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS] + f"\n... trimmed, {len(text)} chars total"

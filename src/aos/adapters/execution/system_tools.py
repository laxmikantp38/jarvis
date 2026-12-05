"""The machine itself: PowerShell, system state, and processes.

These are what let a message from a phone do something on the desk. Two can
do real harm (a kill, an arbitrary script), and neither decides whether it may
run - the executor and its approval taps do that before any invoke is reached.
What lives here is the second wall: a refusal to kill this process, or the
parts of Windows that blue-screen when killed.

The process runner and PowerShell helpers are shared with the desktop and
repository tools, so every spawn hides its window and fails the same way.

Windows is the target. The non-Windows branches exist so the module imports
anywhere, not because anything else is supported.
"""

from __future__ import annotations

import base64
import html
import logging
import os
import platform
import re
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.ports.execution import ToolResult

log = logging.getLogger(__name__)

POWERSHELL_TIMEOUT_SECONDS = 180
SHORT_TIMEOUT_SECONDS = 30
MAX_OUTPUT_CHARS = 20_000
MAX_ERROR_CHARS = 2_000
# A base64 UTF-16 script grows ~2.7x and the Windows command line stops at
# 32k; past this, a script belongs in a file anyway.
MAX_SCRIPT_CHARS = 10_000
MAX_PROCESS_ROWS = 80
MB = 1024 * 1024
GB = 1024 * MB

if sys.platform == "win32":
    # A service started without a console would otherwise flash a window for
    # every PowerShell call.
    _NO_WINDOW = subprocess.CREATE_NO_WINDOW
else:
    _NO_WINDOW = 0

_POWERSHELL = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
# UTF-8 out so non-ASCII text survives the OEM code page; progress off because
# PowerShell otherwise serialises progress records to stderr as CLIXML.
_PREAMBLE = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    "$ProgressPreference = 'SilentlyContinue'\n"
)
# An encoded command reports errors on stderr as serialised CLIXML; these pull
# the human text back out so the model reads "Cannot find path", not XML.
_CLIXML_ERROR = re.compile(r'<S S="Error">(.*?)</S>', re.DOTALL)
_CLIXML_CHAR = re.compile(r"_x([0-9A-Fa-f]{4})_")
# Killing any of these takes Windows down with it, which is never what a
# "kill" from a phone meant.
_UNKILLABLE = frozenset(
    {"system", "system idle process", "csrss.exe", "wininit.exe", "winlogon.exe",
     "smss.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe"}
)  # fmt: skip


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
) -> ToolResult:
    """Run to completion; a non-zero exit is a failed result, never an exception.

    `tail` keeps the end of long output instead of the start, for builds and
    tests whose verdict is the last thing they print. `limit` raises the cut for a
    caller that counts what it reads and must not count a trimmed answer.
    """
    try:
        finished = subprocess.run(  # noqa: S603 - list args, no shell; approved upstream
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=cwd,
            env=env,
            check=False,
            # Nothing can answer a prompt, so a prompt must fail rather than hang.
            stdin=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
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


def powershell_args(script: str) -> list[str]:
    # Encoded rather than -Command: powershell.exe re-parses a -Command string
    # and eats quotes, so a script with "..." in it silently changes meaning.
    encoded = base64.b64encode((_PREAMBLE + script).encode("utf-16-le")).decode("ascii")
    return [*_POWERSHELL, "-EncodedCommand", encoded]


def run_powershell(
    script: str, *, timeout: int, cwd: Path | None = None, env: dict[str, str] | None = None
) -> ToolResult:
    if len(script) > MAX_SCRIPT_CHARS:
        return ToolResult(
            ok=False,
            error=f"script is {len(script)} chars, over {MAX_SCRIPT_CHARS}; write it to a file",
            stage="inputs",
        )
    result = run_process(powershell_args(script), timeout=timeout, cwd=cwd, env=env)
    stderr = result.outputs.get("stderr", "")
    if not stderr.startswith("#< CLIXML"):
        return result
    readable = _from_clixml(stderr)
    error = f"exit {result.outputs.get('exit', '?')}: {readable[:MAX_ERROR_CHARS]}"
    return replace(
        result,
        outputs={**result.outputs, "stderr": readable},
        error=error if not result.ok else "",
    )


def _from_clixml(stderr: str) -> str:
    parts = (
        _CLIXML_CHAR.sub(lambda m: chr(int(m.group(1), 16)), html.unescape(chunk))
        for chunk in _CLIXML_ERROR.findall(stderr)
    )
    return "".join(parts).strip()


def with_env(**values: str) -> dict[str, str]:
    """User text reaches PowerShell through the environment, never spliced into code."""
    return {**os.environ, **values}


@dataclass(frozen=True)
class PowerShell:
    cwd: Path

    @property
    def name(self) -> str:
        return "system.powershell"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        script = inputs.get("script", "").strip()
        if not script:
            return ToolResult(ok=False, error="no script given", stage="inputs")
        log.warning("running PowerShell: %s", script[:120])
        return run_powershell(script, timeout=POWERSHELL_TIMEOUT_SECONDS, cwd=self.cwd)


@dataclass(frozen=True)
class SystemInfo:
    @property
    def name(self) -> str:
        return "system.info"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        del inputs
        memory = psutil.virtual_memory()
        uptime_hours = (time.time() - float(psutil.boot_time())) / 3600
        return ToolResult(
            ok=True,
            outputs={
                "os": platform.platform(),
                "host": socket.gethostname(),
                "uptime": f"{uptime_hours:.1f} hours",
                "cpu": f"{float(psutil.cpu_percent(interval=0.5)):.0f}% of "
                f"{psutil.cpu_count()} logical cores",
                "memory": f"{memory.used / GB:.1f} of {memory.total / GB:.1f} GB used "
                f"({memory.percent:.0f}%)",
                "disks": _disks(),
                "battery": _battery(),
                "top_processes": "\n".join(_process_rows(_snapshot(), 5)),
                "network": _network(),
            },
        )


def _disks() -> str:
    rows = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue  # an empty card reader or unmounted drive; not worth an error
        rows.append(
            f"{part.mountpoint} {usage.free / GB:.0f} GB free of {usage.total / GB:.0f} GB "
            f"({usage.percent:.0f}% used)"
        )
    return "\n".join(rows)


def _battery() -> str:
    battery = psutil.sensors_battery()
    if battery is None:
        return "none (desktop)"
    state = "charging" if battery.power_plugged else "on battery"
    return f"{battery.percent:.0f}% {state}"


def _network() -> str:
    up = [
        name
        for name, stats in psutil.net_if_stats().items()
        if stats.isup and "loopback" not in name.lower()
    ]
    try:
        # A DNS port on a public resolver: proves a route out without a lookup.
        socket.create_connection(("1.1.1.1", 53), timeout=2).close()
        internet = "internet reachable"
    except OSError:
        internet = "internet NOT reachable"
    return f"{internet}; interfaces up: {', '.join(up) or 'none'}"


@dataclass(frozen=True)
class _Proc:
    pid: int
    name: str
    mem_mb: float
    cpu: float


def _snapshot(*, with_cpu: bool = False) -> list[_Proc]:
    """Every process, biggest first. CPU needs two samples, hence the pause."""
    procs = list(psutil.process_iter(["pid", "name", "memory_info"]))
    if with_cpu:
        for proc in procs:
            try:
                proc.cpu_percent(None)
            except psutil.Error:
                continue
        time.sleep(0.5)
    cores = int(psutil.cpu_count() or 1)
    rows = []
    for proc in procs:
        try:
            cpu = float(proc.cpu_percent(None)) / cores if with_cpu else 0.0
            mem = proc.info["memory_info"]
            rows.append(
                _Proc(
                    pid=int(proc.info["pid"]),
                    name=str(proc.info["name"] or "?"),
                    mem_mb=(mem.rss / MB) if mem else 0.0,
                    cpu=cpu,
                )
            )
        except psutil.Error:
            continue  # it exited between the listing and the read
    return sorted(rows, key=lambda row: row.mem_mb, reverse=True)


def _process_rows(procs: list[_Proc], limit: int, *, cpu: bool = False) -> list[str]:
    return [
        f"{p.pid:>6}  {p.name:<32} {p.mem_mb:>8.0f} MB" + (f"  {p.cpu:5.1f}% cpu" if cpu else "")
        for p in procs[:limit]
    ]


@dataclass(frozen=True)
class Processes:
    @property
    def name(self) -> str:
        return "system.processes"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        needle = inputs.get("filter", "").strip().lower()
        procs = [p for p in _snapshot(with_cpu=True) if needle in p.name.lower()]
        rows = _process_rows(procs, MAX_PROCESS_ROWS, cpu=True)
        more = len(procs) - len(rows)
        if more > 0:
            rows.append(f"... and {more} smaller")
        return ToolResult(
            ok=True,
            outputs={
                "processes": "\n".join(rows) or "nothing matches",
                "count": str(len(procs)),
            },
        )


def _protected_pids() -> set[int]:
    """This process, what started it, and what it started: killing any ends the assistant."""
    me = psutil.Process()
    family = [me, *me.parents(), *me.children(recursive=True)]
    return {int(proc.pid) for proc in family} | {0, 4}


def _matching(target: str) -> list[psutil.Process]:
    if target.isdigit():
        try:
            return [psutil.Process(int(target))]
        except psutil.NoSuchProcess:
            return []
    wanted = target.lower()
    alternative = wanted if wanted.endswith(".exe") else f"{wanted}.exe"
    return [
        proc
        for proc in psutil.process_iter(["name"])
        if str(proc.info["name"] or "").lower() in {wanted, alternative}
    ]


def _end(proc: psutil.Process) -> str:
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except psutil.TimeoutExpired:
        proc.kill()  # it ignored the polite request
        return "killed"
    return "terminated"


@dataclass(frozen=True)
class KillProcess:
    @property
    def name(self) -> str:
        return "system.kill"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        target = inputs.get("target", "").strip()
        if not target:
            return ToolResult(ok=False, error="no target given", stage="inputs")
        if target.lower() in _UNKILLABLE:
            return ToolResult(ok=False, error=f"{target} is part of Windows", stage="refused")
        procs = _matching(target)
        if not procs:
            return ToolResult(ok=False, error=f"no process matches {target}", stage="match")

        protected = _protected_pids()
        landed: list[str] = []
        skipped: list[str] = []
        for proc in procs:
            label = f"{proc.pid}"
            try:
                label = f"{proc.name()} ({proc.pid})"
                if proc.pid in protected or proc.name().lower() in _UNKILLABLE:
                    skipped.append(f"{label}: protected, it is me or Windows")
                    continue
                landed.append(f"{_end(proc)} {label}")
            except psutil.NoSuchProcess:
                landed.append(f"{label} had already exited")
            except psutil.AccessDenied:
                skipped.append(f"{label}: access denied (needs admin)")
        return ToolResult(
            ok=bool(landed),
            landed=tuple(landed),
            not_landed=tuple(skipped),
            error="" if landed else "; ".join(skipped),
            stage="" if landed else "refused",
        )

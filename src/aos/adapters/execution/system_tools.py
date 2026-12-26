"""The machine itself: scripts, system state, and processes.

These are what let a message from a phone do something on the desk. Two can
do real harm (a kill, an arbitrary script), and neither decides whether it may
run - the executor and its approval taps do that before any invoke is reached.
What lives here is the second wall: a refusal to kill this process, or the
parts of the system that take it down when killed.

What differs per operating system comes from `aos.platforms` (its `machine` module).
"""

from __future__ import annotations

import logging
import platform
import socket
import time
from dataclasses import dataclass
from pathlib import Path

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.platforms import part
from aos.platforms.process import (
    MAX_OUTPUT_CHARS,
    SHORT_TIMEOUT_SECONDS,
    run_process,
    trimmed,
    with_env,
)
from aos.ports.execution import ToolResult

__all__ = ["MAX_OUTPUT_CHARS", "SHORT_TIMEOUT_SECONDS", "run_process", "trimmed", "with_env"]
"""The shared runner lives in `aos.platforms.process`; the tools that use it import it here."""

log = logging.getLogger(__name__)

POWERSHELL_TIMEOUT_SECONDS = 180
MAX_PROCESS_ROWS = 80
MB = 1024 * 1024
GB = 1024 * MB

machine = part("machine")


@dataclass(frozen=True)
class PowerShell:
    """The computer's own script language: PowerShell on Windows, the shell elsewhere."""

    cwd: Path

    @property
    def name(self) -> str:
        return "system.powershell"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        script = inputs.get("script", "").strip()
        if not script:
            return ToolResult(ok=False, error="no script given", stage="inputs")
        log.warning("running %s: %s", machine.SCRIPT_LANGUAGE, script[:120])
        ran: ToolResult = machine.run_script(
            script, timeout=POWERSHELL_TIMEOUT_SECONDS, cwd=self.cwd
        )
        return ran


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
    for disk in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(disk.mountpoint)
        except OSError:
            continue  # an empty card reader or unmounted drive; not worth an error
        rows.append(
            f"{disk.mountpoint} {usage.free / GB:.0f} GB free of {usage.total / GB:.0f} GB "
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
        if target.lower() in machine.UNKILLABLE:
            return ToolResult(ok=False, error=f"{target} is part of {machine.SYSTEM}", stage="refused")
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
                if proc.pid in protected or proc.name().lower() in machine.UNKILLABLE:
                    skipped.append(f"{label}: protected, it is me or {machine.SYSTEM}")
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

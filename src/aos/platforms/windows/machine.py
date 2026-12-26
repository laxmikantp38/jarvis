"""The Windows PC itself: PowerShell, power, notifications, clipboard, sounds and idle time.

Everything here moved unchanged from the shared tools, so Windows behaves as it always has.
"""

from __future__ import annotations

import base64
import ctypes
import html
import logging
import os
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from aos.platforms.process import (
    MAX_ERROR_CHARS,
    SHORT_TIMEOUT_SECONDS,
    run_process,
    with_env,
)
from aos.ports.execution import ToolResult

if sys.platform == "win32":
    import winsound

log = logging.getLogger(__name__)

COMPUTER = "Windows PC"
SYSTEM = "Windows"
SCRIPT_LANGUAGE = "PowerShell"
SHUTDOWN_DELAY_SECONDS = 60
NOTIFY_SECONDS = 10
# A base64 UTF-16 script grows ~2.7x and the Windows command line stops at
# 32k; past this, a script belongs in a file anyway.
MAX_SCRIPT_CHARS = 10_000

if sys.platform == "win32":
    DETACHED: dict[str, Any] = {
        "creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    }
else:
    DETACHED = {}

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
UNKILLABLE = frozenset(
    {"system", "system idle process", "csrss.exe", "wininit.exe", "winlogon.exe",
     "smss.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe"}
)  # fmt: skip

POWER: dict[str, list[str]] = {
    "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
    # With hibernation enabled Windows hibernates instead; both wake the same way.
    "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    "restart": ["shutdown.exe", "/r", "/t", str(SHUTDOWN_DELAY_SECONDS)],
    "shutdown": ["shutdown.exe", "/s", "/t", str(SHUTDOWN_DELAY_SECONDS)],
    "cancel": ["shutdown.exe", "/a"],
}
# These return only after the machine wakes or unlocks, so they are not waited on.
FIRE_AND_FORGET = frozenset({"lock", "sleep"})

# The text arrives through the environment so nothing the model wrote is ever
# parsed as PowerShell.
_BALLOON = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$icon = New-Object System.Windows.Forms.NotifyIcon
$icon.Icon = [System.Drawing.SystemIcons]::Information
$icon.BalloonTipTitle = $env:AOS_NOTIFY_TITLE
$icon.BalloonTipText = $env:AOS_NOTIFY_TEXT
$icon.Visible = $true
$icon.ShowBalloonTip({NOTIFY_SECONDS * 1000})
Start-Sleep -Seconds {NOTIFY_SECONDS}
$icon.Dispose()
"""

FONT_DIRS = (Path("C:/Windows/Fonts"),)
FONT_NAMES: dict[str, str] = {}
TAILSCALE = Path(r"C:\Program Files\Tailscale\tailscale.exe")


def ffprobe_folders() -> list[Path]:
    packages = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    return [
        *sorted(packages.glob("*FFmpeg*/*/bin")),
        Path("C:/ffmpeg/bin"),
        Path("C:/Program Files/ffmpeg/bin"),
    ]


def prepare() -> None:
    """Python uses Windows' own certificates; nothing to do."""


def powershell_args(script: str) -> list[str]:
    # Encoded rather than -Command: powershell.exe re-parses a -Command string
    # and eats quotes, so a script with "..." in it silently changes meaning.
    encoded = base64.b64encode((_PREAMBLE + script).encode("utf-16-le")).decode("ascii")
    return [*_POWERSHELL, "-EncodedCommand", encoded]


def run_script(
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


def _spawn(args: list[str], env: dict[str, str] | None = None) -> None:
    subprocess.Popen(  # noqa: S603 - list args, no shell
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        env=env,
        **DETACHED,
    )


def notify(title: str, text: str) -> None:
    try:
        env = with_env(AOS_NOTIFY_TEXT=text, AOS_NOTIFY_TITLE=title)
        _spawn(powershell_args(_BALLOON), env=env)
    except OSError:
        # No PowerShell is unlikely, but msg.exe is a cruder way to the same end.
        _spawn(["msg.exe", "*", f"{title}: {text}"])


def read_clipboard() -> ToolResult:
    return run_script("Get-Clipboard -Raw", timeout=SHORT_TIMEOUT_SECONDS)


def write_clipboard(text: str) -> ToolResult:
    return run_script(
        "Set-Clipboard -Value $env:AOS_CLIPBOARD",
        timeout=SHORT_TIMEOUT_SECONDS,
        env=with_env(AOS_CLIPBOARD=text),
    )


def shell_open(target: str) -> None:
    """Whatever Windows would do on a double-click, including App Paths lookups."""
    if sys.platform == "win32":
        os.startfile(target)  # noqa: S606 - opening is the tool's whole purpose


def open_app(name: str, args: list[str]) -> None:
    """Not on PATH, but Windows may still know it (chrome, excel) via App Paths."""
    del args
    shell_open(name)


def beep(hertz: int, milliseconds: int) -> bool:
    if sys.platform != "win32":
        return False
    try:
        winsound.Beep(hertz, milliseconds)
    except RuntimeError as failure:  # pragma: no cover - no audio device
        log.debug("winsound failed: %s", failure)
        return False
    return True


def idle_seconds() -> float | None:
    """Seconds since the last input in this Windows session, or None on failure."""

    class _LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = _LastInput()
    info.cbSize = ctypes.sizeof(_LastInput)
    windll = getattr(ctypes, "windll", None)
    if windll is None or not windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    now = int(windll.kernel32.GetTickCount()) & 0xFFFFFFFF
    last = int(info.dwTime)
    return float((now - last) & 0xFFFFFFFF) / 1000.0

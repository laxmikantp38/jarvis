"""The desk: opening things, the screen, power, toasts and the clipboard.

Split from the system tools only to keep both modules readable. The same rule
holds: none of these decides whether it may run. Shutdown and restart carry a
60 second delay as a second wall, because the one approval tap that matters
most is the one sent by mistake, and `system.power cancel` can still undo it.

Anything that could outlive the call (an app, a balloon tip, a lock screen) is
spawned detached, so the tick loop never waits on a window someone has to close.
"""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aos.adapters.execution.filesystem import Confined
from aos.adapters.execution.system_tools import (
    SHORT_TIMEOUT_SECONDS,
    powershell_args,
    run_powershell,
    run_process,
    trimmed,
    with_env,
)
from aos.ports.execution import ToolResult

log = logging.getLogger(__name__)

if sys.platform == "win32":
    _DETACHED = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
else:
    _DETACHED = 0

SHUTDOWN_DELAY_SECONDS = 60
NOTIFY_SECONDS = 10

_POWER: dict[str, list[str]] = {
    "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
    # With hibernation enabled Windows hibernates instead; both wake the same way.
    "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    "restart": ["shutdown.exe", "/r", "/t", str(SHUTDOWN_DELAY_SECONDS)],
    "shutdown": ["shutdown.exe", "/s", "/t", str(SHUTDOWN_DELAY_SECONDS)],
    "cancel": ["shutdown.exe", "/a"],
}
# These return only after the machine wakes or unlocks, so they are not waited on.
_FIRE_AND_FORGET = frozenset({"lock", "sleep"})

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


def _spawn(args: list[str], env: dict[str, str] | None = None) -> None:
    """Start and walk away. Raises OSError if it cannot start at all."""
    subprocess.Popen(  # noqa: S603 - list args, no shell; approved upstream
        args,
        creationflags=_DETACHED,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        env=env,
    )


def _shell_open(target: str) -> None:
    """Whatever Windows would do on a double-click, including App Paths lookups."""
    if sys.platform == "win32":
        os.startfile(target)  # noqa: S606 - opening is the tool's whole purpose
    else:
        webbrowser.open(target)


def _opened(what: str, verb: str = "opened") -> ToolResult:
    return ToolResult(ok=True, outputs={"opened": what}, landed=(f"{verb} {what}",))


@dataclass(frozen=True)
class OpenThing:
    """A URL, a file or folder under the roots, or an app by name."""

    roots: tuple[Path, ...]

    @property
    def name(self) -> str:
        return "system.open"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        target = inputs.get("target", "").strip()
        if not target:
            return ToolResult(ok=False, error="no target given", stage="inputs")
        try:
            if target.lower().startswith(("http://", "https://")):
                webbrowser.open(target)
                return _opened(target)
            if any(mark in target for mark in ("/", "\\", ":")):
                path = Confined(self.roots).resolve(target)
                if not path.exists():
                    return ToolResult(ok=False, error=f"{path} does not exist", stage="open")
                _shell_open(str(path))
                return _opened(str(path))
            return _launch(target, inputs.get("args", ""))
        except PermissionError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="confinement")
        except (OSError, ValueError) as failure:
            return ToolResult(ok=False, error=f"could not open {target}: {failure}", stage="open")


def _launch(app: str, raw_args: str) -> ToolResult:
    """Detached, so the app outlives the call and never ties up the tick loop."""
    exe = shutil.which(app)
    if exe is None:
        # Not on PATH, but Windows may still know it (chrome, excel) via App Paths.
        _shell_open(app)
        return _opened(app, "started")
    args = shlex.split(raw_args, posix=False) if raw_args else []
    _spawn([exe, *args])
    return _opened(exe, "started")


@dataclass(frozen=True)
class Screenshot:
    out_dir: Path

    @property
    def name(self) -> str:
        return "system.screenshot"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        del inputs
        from PIL import ImageGrab  # noqa: PLC0415 - Pillow is heavy; only pay for it here

        try:
            image = ImageGrab.grab(all_screens=True)
            self.out_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
            path = (self.out_dir / f"screenshot-{stamp}.png").resolve()
            image.save(path, format="PNG")
        except OSError as failure:
            # A locked workstation has no desktop to grab, and says so this way.
            return ToolResult(ok=False, error=f"could not grab the screen: {failure}", stage="grab")
        return ToolResult(
            ok=True,
            outputs={"file": str(path), "size": f"{image.width}x{image.height}"},
            landed=(f"saved {path.name}",),
        )


@dataclass(frozen=True)
class Power:
    @property
    def name(self) -> str:
        return "system.power"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        action = inputs.get("action", "").strip().lower()
        args = _POWER.get(action)
        if args is None:
            known = "|".join(_POWER)
            return ToolResult(ok=False, error=f"action must be one of {known}", stage="inputs")

        log.warning("power action: %s", action)
        if action in _FIRE_AND_FORGET:
            try:
                _spawn(args)
            except OSError as failure:
                return ToolResult(ok=False, error=str(failure), stage="spawn")
            return ToolResult(ok=True, outputs={"action": action}, landed=(f"{action} sent",))

        result = run_process(args, timeout=SHORT_TIMEOUT_SECONDS)
        if not result.ok:
            return result
        undo = f"in {SHUTDOWN_DELAY_SECONDS}s; send action=cancel to stop it"
        note = {
            "cancel": "pending shutdown or restart cancelled",
            "restart": f"restarting {undo}",
            "shutdown": f"shutting down {undo}",
        }[action]
        return ToolResult(ok=True, outputs={"action": action, "note": note}, landed=(note,))


@dataclass(frozen=True)
class Notify:
    @property
    def name(self) -> str:
        return "system.notify"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        text = inputs.get("text", "").strip()
        if not text:
            return ToolResult(ok=False, error="no text given", stage="inputs")
        title = inputs.get("title", "").strip() or "Assistant"
        env = with_env(AOS_NOTIFY_TEXT=text[:250], AOS_NOTIFY_TITLE=title[:60])
        try:
            _spawn(powershell_args(_BALLOON), env=env)
        except OSError:
            # No PowerShell is unlikely, but msg.exe is a cruder way to the same end.
            try:
                _spawn(["msg.exe", "*", f"{title}: {text}"])
            except OSError as failure:
                return ToolResult(ok=False, error=f"no way to notify: {failure}", stage="spawn")
        return ToolResult(ok=True, outputs={"shown": text[:250]}, landed=("notification shown",))


@dataclass(frozen=True)
class Clipboard:
    """With text, sets the clipboard; without, reads it."""

    @property
    def name(self) -> str:
        return "system.clipboard"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        text = inputs.get("text", "")
        if text:
            result = run_powershell(
                "Set-Clipboard -Value $env:AOS_CLIPBOARD",
                timeout=SHORT_TIMEOUT_SECONDS,
                env=with_env(AOS_CLIPBOARD=text),
            )
            if not result.ok:
                return result
            return ToolResult(
                ok=True,
                outputs={"chars": str(len(text))},
                landed=(f"copied {len(text)} chars to the clipboard",),
            )

        result = run_powershell("Get-Clipboard -Raw", timeout=SHORT_TIMEOUT_SECONDS)
        if not result.ok:
            return result
        content = result.outputs.get("stdout", "").removesuffix("\r\n").removesuffix("\n")
        return ToolResult(ok=True, outputs={"text": trimmed(content) or "(clipboard is empty)"})
